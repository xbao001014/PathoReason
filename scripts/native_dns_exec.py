"""Bind the private resolver, drop mount capabilities, then exec the native engine."""
import argparse,os,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pathoreason.native_dns import install_resolver
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--resolv-file',type=Path,required=True)
parser.add_argument('--parent-user-ns',required=True)
parser.add_argument('--parent-mount-ns',required=True)
parser.add_argument('command',nargs=argparse.REMAINDER)
args=parser.parse_args();command=args.command
if command and command[0]=='--':command=command[1:]
if not command:parser.error('native command required')
install_resolver(args.resolv_file,args.parent_user_ns,args.parent_mount_ns)
os.execvpe(command[0],command,os.environ)
