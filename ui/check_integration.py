"""AST gate against rebuilding shared screens in production controllers.

Requires tree-sitter, tree-sitter-javascript and tree-sitter-rust.
"""

import re
import sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
project_env=HERE.parent/'.venv'
for site_packages in [project_env/'Lib/site-packages',*project_env.glob('lib/python*/site-packages')]:
    if site_packages.is_dir():sys.path.insert(0,str(site_packages))
try:
    from tree_sitter import Language,Parser
    import tree_sitter_javascript,tree_sitter_rust
except ImportError as error:
    raise SystemExit('Install ui/requirements-verification.txt in the active Python environment or replay-app/.venv to run the integration AST gate') from error


def descendants(node):
    yield node
    for child in node.named_children:
        yield from descendants(child)


def javascript_failures(source,entries,required_components,external_boundaries=(),full_program=False):
    data=source.encode();tree=Parser(Language(tree_sitter_javascript.language())).parse(data)
    if tree.root_node.has_error:return ['JavaScript syntax error']
    text=lambda node:data[node.start_byte:node.end_byte].decode()
    def component_names(expression):
        if expression.type=='string':return {text(expression)[1:-1]}
        parent=expression.parent
        while parent:
            if parent.type=='for_in_statement' and expression.type=='identifier':
                left,right=parent.child_by_field_name('left'),parent.child_by_field_name('right')
                if left.type=='array_pattern' and right.type=='array':
                    names=[text(child) for child in left.named_children]
                    if text(expression) in names:
                        index=names.index(text(expression));values=set()
                        for row in right.named_children:
                            if row.type!='array' or len(row.named_children)<=index or row.named_children[index].type!='string':return set()
                            values.add(text(row.named_children[index])[1:-1])
                        return values
            parent=parent.parent
        return set()
    definitions={}
    for node in descendants(tree.root_node):
        if node.type=='function_declaration':
            definitions[text(node.child_by_field_name('name'))]=node
        elif node.type=='variable_declarator':
            value=node.child_by_field_name('value')
            if value and value.type in {'arrow_function','function_expression'}:
                definitions[text(node.child_by_field_name('name'))]=value
    if full_program:definitions['<module>']=tree.root_node
    pending=list(entries);seen=set();failures=[];components=set()
    if full_program:pending.append('<module>')
    while pending:
        name=pending.pop()
        if name in seen:continue
        seen.add(name)
        if name in external_boundaries:continue
        if name not in definitions:
            failures.append(f'Missing real controller entry {name}');continue
        for node in descendants(definitions[name]):
            if node.type=='call_expression':
                function=text(node.child_by_field_name('function'))
                leaf=function.rsplit('.',1)[-1]
                if leaf in definitions:pending.append(leaf)
                if leaf in {'createElement','createElementNS','insertAdjacentHTML','el'}:
                    failures.append(f'{name}: bespoke DOM composition {function}; render a shared component')
                if function=='SharedDOM.render':
                    arguments=node.child_by_field_name('arguments').named_children
                    names=component_names(arguments[0]) if arguments else set()
                    if not names:failures.append(f'{name}: shared component must be statically named')
                    else:components.update(names)
            if node.type=='assignment_expression':
                left=text(node.child_by_field_name('left'))
                if re.search(r'\.(?:innerHTML|outerHTML|style)(?:\b|\.)',left):
                    failures.append(f'{name}: controller assigns presentation {left}; move it to shared tree/adapter')
    for component in set(required_components)-components:failures.append(f'Missing actual SharedDOM.render({component}) entry')
    return failures


def rust_failures(source):
    data=source.encode();tree=Parser(Language(tree_sitter_rust.language())).parse(data)
    if tree.root_node.has_error:return ['Rust syntax error']
    text=lambda node:data[node.start_byte:node.end_byte].decode()
    failures=[];shared_application=False
    primitives={'label','button','checkbox','slider','flex_row','flex_col','portal','image','zstack','textbox','text_input','spinner'}
    for node in descendants(tree.root_node):
        if node.type!='call_expression':continue
        function=text(node.child_by_field_name('function'))
        if function.rsplit('::',1)[-1] in primitives:
            failures.append(f'Native entry builds {function}; move primitive composition to shared_ui adapter')
        if function=='shared_ui::component' and '"Application"' in text(node):shared_application=True
    if not shared_application:failures.append('Native entry does not render shared Application')
    return failures


def check_files():
    root=HERE.parent
    history=(root/'history.html').read_text(encoding='utf8')
    scripts='\n'.join(re.findall(r'<script>(.*?)</script>',history,re.S))
    checks={
        'history.html':javascript_failures(scripts,['render','remountHeader'],['Application'],full_program=True),
        'match_controller.js':javascript_failures((root/'match_controller.js').read_text(encoding='utf8'),['render','renderSnapshot'],['Application','SnapshotDialog','HoverReadout'],full_program=True),
    }
    return [f'{name}: {failure}' for name,failures in checks.items() for failure in failures]


if __name__=='__main__':
    failures=check_files()
    if failures:raise SystemExit('\n'.join(failures))
    print('Production entrypoints consume shared screens; no controller primitive composition found')
