"""Optional resolver fallback inside an engine-only Linux mount namespace."""
from __future__ import annotations
import ctypes
import ipaddress
import json
import os
import shutil
import sys
from pathlib import Path
from .provider_config import atomic_private


def servers(config):
    value=config.get('native_dns_fallback_servers',[])
    if not isinstance(value,list) or len(value)>2:raise ValueError('native_dns_servers_invalid')
    result=[]
    for raw in value:
        try:
            if not isinstance(raw,str):raise ValueError()
            address=ipaddress.ip_address(raw)
            if address.is_unspecified or address.is_multicast or address.is_loopback:raise ValueError()
        except ValueError:raise ValueError('native_dns_servers_invalid') from None
        if str(address) not in result:result.append(str(address))
    return result


def resolver_document(original,fallback):
    existing=[];other=[];options=[]
    for line in original.splitlines():
        fields=line.split('#',1)[0].split()
        if not fields:continue
        if fields[0]=='nameserver' and len(fields)>1:
            try:address=str(ipaddress.ip_address(fields[1]))
            except ValueError:continue
            if address not in existing and address not in fallback:existing.append(address)
        elif fields[0]=='options':
            options.extend(v for v in fields[1:] if not v.startswith(('timeout:','attempts:')) and v!='rotate')
        elif fields[0] in ('search','domain','sortlist'):other.append(' '.join(fields))
    # glibc supports three nameservers. Retain host resolution first for private domains.
    selected=existing[:3-len(fallback)]+list(fallback)
    return '# PathoReason engine-private resolver; host resolver is unchanged.\n'+''.join('nameserver '+v+'\n' for v in selected)+'\n'.join(other)+('\n' if other else '')+'options '+' '.join(dict.fromkeys([*options,'timeout:1','attempts:1']))+'\n'


def launch_command(command,config,control,root,python):
    fallback=servers(config)
    if not fallback:return command
    unshare=shutil.which('unshare')
    if not sys.platform.startswith('linux') or not unshare:raise RuntimeError('native_dns_namespace_unavailable')
    path=Path(control)/'opencode-resolv.conf'
    atomic_private(path,resolver_document(Path('/etc/resolv.conf').read_text(),fallback).encode())
    # Receive later host NAS mounts without propagating the private resolver outward.
    # Keep the host UID/GID. Mount capability exists only until the resolver is bound.
    return [unshare,'--user','--map-current-user','--keep-caps','--mount','--propagation','slave',str(python),str(Path(root)/'scripts/native_dns_exec.py'),'--resolv-file',str(path),'--parent-user-ns',str(Path('/proc/self/ns/user').readlink()),'--parent-mount-ns',str(Path('/proc/self/ns/mnt').readlink()),'--',*command]


def private_namespaces(parent_user,parent_mount):
    return all(str(Path('/proc/self/ns/'+kind).readlink())!=old for kind,old in [('user',parent_user),('mnt',parent_mount)])


def install_resolver(source,parent_user,parent_mount):
    # Refuse to bind anything if called directly in the host namespace.
    if not private_namespaces(parent_user,parent_mount):raise RuntimeError('native_dns_private_namespace_required')
    source=Path(source)
    if source.is_symlink() or not source.is_file():raise ValueError('native_dns_file_invalid')
    target=Path('/etc/resolv.conf').resolve(strict=True)
    libc=ctypes.CDLL(None,use_errno=True)
    def check(result):
        if result!=0:raise OSError(ctypes.get_errno(),'native_dns_namespace_setup_failed')
    check(libc.mount(os.fsencode(source),os.fsencode(target),None,4096,None))  # MS_BIND
    check(libc.mount(None,os.fsencode(target),None,4096|32|1,None))  # BIND|REMOUNT|RDONLY
    # No namespace capabilities reach the engine or research subprocesses.
    check(libc.prctl(47,4,0,0,0))  # PR_CAP_AMBIENT_CLEAR_ALL
    class Header(ctypes.Structure):_fields_=[('version',ctypes.c_uint32),('pid',ctypes.c_int)]
    class Data(ctypes.Structure):_fields_=[('effective',ctypes.c_uint32),('permitted',ctypes.c_uint32),('inheritable',ctypes.c_uint32)]
    check(libc.capset(ctypes.byref(Header(0x20080522,0)),ctypes.byref((Data*2)())))
