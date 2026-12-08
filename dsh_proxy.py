#!/usr/bin/env python3
"""dsh web 端口映射+token自动注入: 0.0.0.0:3081 -> 127.0.0.1:3080"""
import socket, threading, re

LISTEN_HOST='0.0.0.0'
LISTEN_PORT=3081
TARGET_HOST='127.0.0.1'
TARGET_PORT=3080
TOKEN_FILE='/tmp/dsh_token.txt'

def get_token():
    try: return open(TOKEN_FILE).read().strip()
    except Exception: return ''

def pipe_to_upstream(src, dst):
    """客户端->服务器: 在首个请求注入token"""
    try:
        first = True
        while True:
            data = src.recv(65536)
            if not data: break
            if first:
                first = False
                try:
                    tok = get_token()
                    if tok:
                        text = data.decode('utf-8', 'replace')
                        m = re.match(r'^(GET|POST|HEAD|PUT|DELETE) ([^ ]+) (HTTP/[\d.]+)', text)
                        if m and 'token=' not in m.group(2):
                            method, path, ver = m.groups()
                            sep = '&' if '?' in path else '?'
                            new_line = f'{method} {path}{sep}token=***{ver}'
                            text = text.replace(f'{method} {path} {ver}', new_line, 1)
                            data = text.encode('utf-8')
                except Exception:
                    pass
            dst.sendall(data)
    except Exception:
        pass
    finally:
        try: dst.shutdown(socket.SHUT_WR)
        except Exception: pass

def pipe_back(src, dst):
    try:
        while True:
            data = src.recv(65536)
            if not data: break
            dst.sendall(data)
    except Exception:
        pass
    finally:
        try: dst.shutdown(socket.SHUT_WR)
        except Exception: pass

def handle(client, addr):
    upstream=None
    try:
        upstream = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        upstream.settimeout(60)
        upstream.connect((TARGET_HOST, TARGET_PORT))
        upstream.settimeout(None)
        client.settimeout(None)
        t1=threading.Thread(target=pipe_to_upstream, args=(client,upstream), daemon=True)
        t2=threading.Thread(target=pipe_back, args=(upstream,client), daemon=True)
        t1.start(); t2.start(); t1.join(); t2.join()
    except Exception as e:
        print(f'[proxy] {addr}: {e}', flush=True)
    finally:
        for s in (client, upstream):
            try:
                if s: s.close()
            except Exception: pass

def main():
    srv=socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((LISTEN_HOST, LISTEN_PORT))
    srv.listen(100)
    print(f'[proxy] {LISTEN_HOST}:{LISTEN_PORT} -> {TARGET_HOST}:{TARGET_PORT}', flush=True)
    while True:
        try:
            c,a=srv.accept()
            threading.Thread(target=handle, args=(c,a), daemon=True).start()
        except Exception as e:
            print(f'[proxy] accept: {e}', flush=True)

if __name__=='__main__':
    main()
