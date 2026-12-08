"""Pure packet1031 parsing from native-derived selector and byte-transform tables."""
import json,pathlib,struct
ARTIFACT=json.loads((pathlib.Path(__file__).parent/'assets'/'packet1031-16.21.json').read_text())

def decode(payload,*,require_full=True):
 if isinstance(payload,str):payload=bytes.fromhex(payload)
 if len(payload)<4:raise ValueError('Truncated packet1031 tagged header')
 header=int.from_bytes(payload[:4],'little');cursor=4;fields={};raw_fields=[]
 for field in ARTIFACT['fields']:
  offset=field['objectOffset'];selector=(header>>field['selectorBitOffset'])&((1<<field['selectorBitLength'])-1);start=cursor;reader=field['reader'];value=None
  if reader=='header-bit':value=selector;category='header-bit'
  else:
   case=field['cases'][selector];category=case['category']
   if category=='constant':value=field.get('constants',{}).get(str(selector))
   elif reader.startswith('fixed'):
    size=1 if reader.startswith('fixed1')else 4
    if cursor+size>len(payload):raise ValueError(f'Truncated field{offset}')
    raw=payload[cursor:cursor+size];cursor+=size
    if reader=='fixed4-f32':value=struct.unpack('>f',bytes(ARTIFACT['byteTransforms'][str(offset)][b]for b in raw))[0]
   elif reader.startswith('varuint'):
    mapping=ARTIFACT['byteTransforms'][str(offset)];integer=0
    for shift in range(0,35,7):
     if cursor>=len(payload):raise ValueError(f'Truncated varuint field{offset}')
     byte=mapping[payload[cursor]];cursor+=1;integer|=(byte&127)<<shift
     if not byte&128:break
    else:raise ValueError(f'Overlong varuint field{offset}')
    integer&=0xffffffff
    value=(integer^0x40000000)if reader=='varuint-netid'and integer&0xffffff else integer
   else:raise ValueError(f'Unsupported native reader{reader}')
  fields[offset]=value
  raw_fields.append({'offset':offset,'selector':selector,'category':category,'wireHex':payload[start:cursor].hex(),'value':value})
 if require_full and cursor!=len(payload):raise ValueError(f'Unconsumed packet1031 bytes:{len(payload)-cursor}')
 return {'consumed':cursor,'amount':fields[28],'field24':fields[40],'field40':fields[44],'fields':raw_fields}

