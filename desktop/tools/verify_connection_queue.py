"""Verify complete Chromium asset bursts while a replay-like JSON worker holds the GIL.

Run: python desktop/tools/verify_connection_queue.py --electron PATH/TO/electron.exe
Uses a headless Electron networking context, temporary profile, and isolated servers;
never opens a window, touches the running app, or reads user caches.
"""

import argparse
import functools
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from match_history.server import Handler, ReplayHTTPServer  # noqa: E402 — standalone tool bootstraps repository imports.


def serve():
    servers = []
    ports = {}
    for name, server_type in [("before", ThreadingHTTPServer), ("after", ReplayHTTPServer)]:
        server = server_type(("127.0.0.1", 0), functools.partial(Handler, directory=str(ROOT)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        ports[name] = server.server_port
        servers.append(server)
    print(json.dumps(ports), flush=True)
    # Standard-library JSON processing mirrors the GIL-holding work in the importer.
    value = [{"x": list(range(10000))} for _ in range(500)]
    while True:
        json.dumps(value)
        time.sleep(0.03)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--electron", type=Path)
    args = parser.parse_args()
    if args.serve:
        return serve()
    if not args.electron:
        parser.error("--electron is required")
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--serve"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        ports = json.loads(process.stdout.readline())
        paths = [
            "/history.html",
            "/ui/generated/web_ui.js",
            "/shared_dom.js",
            "/killmap.js",
            "/stats_explorer.js",
            "/match_overview.js",
            "/match_controller.js",
            "/assets/champions/Vladimir.png",
            "/assets/BeaufortforLOL-Bold.woff",
            "/assets/match-catalog.json",
        ]
        expected = {
            name: hashlib.sha256((ROOT / name.lstrip("/")).read_bytes()).hexdigest()
            for name in paths
        }
        with tempfile.TemporaryDirectory(prefix="match-queue-check-") as directory:
            folder = Path(directory)
            script = folder / "probe.cjs"
            script.write_text(
                """const {app,net}=require('electron'),crypto=require('node:crypto');
app.setPath('userData',__dirname+'/profile');
app.whenReady().then(async()=>{
const ports=PORTS, paths=PATHS,expected=EXPECTED,results={};
for(const [name,port]of Object.entries(ports)){
 results[name]={total:0,failures:[]};
 for(let round=0;round<16;round++){
  const batch=await Promise.all(paths.map(async file=>{
   try{const response=await net.fetch('http://127.0.0.1:'+port+file,round%2?{cache:'reload'}:{});const bytes=Buffer.from(await response.arrayBuffer());const digest=crypto.createHash('sha256').update(bytes).digest('hex');if(response.status!==200||digest!==expected[file])throw Error('Incomplete or incorrect resource');return null;}
   catch(error){return {round,file,error:error.message};}
  }));results[name].total+=batch.length;results[name].failures.push(...batch.filter(Boolean));
 }
}
console.log(JSON.stringify(results));app.quit();
}).catch(error=>{console.error(error);app.exit(1);});
""".replace("PORTS", json.dumps(ports))
                .replace("PATHS", json.dumps(paths))
                .replace("EXPECTED", json.dumps(expected)),
                encoding="utf-8",
            )
            startup = None
            if sys.platform == "win32":
                startup = subprocess.STARTUPINFO()
                startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startup.wShowWindow = 0
            result = subprocess.run(
                [str(args.electron.resolve()), str(script)],
                capture_output=True,
                text=True,
                timeout=40,
                startupinfo=startup,
            )
            if result.returncode:
                raise RuntimeError(result.stderr)
            report = json.loads(
                next(line for line in result.stdout.splitlines() if line.startswith("{"))
            )
            report.update(
                {
                    "assetHashValidation": True,
                    "jsonGILLoad": True,
                    "beforeQueue": ThreadingHTTPServer.request_queue_size,
                    "afterQueue": ReplayHTTPServer.request_queue_size,
                }
            )
            print(json.dumps(report, indent=2))
            if report["after"]["failures"]:
                raise SystemExit("Expanded production queue failed the complete-asset burst check")
    finally:
        process.terminate()
        process.communicate(timeout=10)


if __name__ == "__main__":
    main()
