"""外部Agent文件纠正交换；不调用模型。import默认只校验，--apply才追加版本。"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from app.external_review import export_candidate, import_candidate

parser = argparse.ArgumentParser(description=__doc__)
commands = parser.add_subparsers(dest='command', required=True)
export = commands.add_parser('export')
export.add_argument('--version',type=int,required=True)
export.add_argument('--directory',type=Path,required=True)
load = commands.add_parser('import')
load.add_argument('--file',type=Path,required=True)
load.add_argument('--apply',action='store_true')
args = parser.parse_args()
if args.command == 'export':
    result = export_candidate(args.version,args.directory)
else:
    result = import_candidate(args.file,args.apply)
print(json.dumps(result,ensure_ascii=False,indent=2))
