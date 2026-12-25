from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
LOG = open('/private/tmp/kb-s579-20261226/stub.log', 'a', buffering=1)
class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def _send(self, obj, code=200):
        body = __import__('json').dumps(obj).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        LOG.write('GET %s auth=%s\n' % (self.path, 'Bearer' if self.headers.get('Authorization') else 'none'))
        if self.path.split('?')[0].endswith('/models'):
            if self.headers.get('Authorization') != 'Bearer sk-test-stub-key':
                return self._send({'error': {'message': 'unauthorized'}}, 401)
            return self._send({'object': 'list', 'data': [
                {'id': 'stub-chat-a', 'object': 'model', 'owned_by': 'stub'},
                {'id': 'stub-chat-b', 'object': 'model', 'owned_by': 'stub'},
            ]})
        return self._send({'error': {'message': 'not found'}}, 404)
    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        raw = self.rfile.read(length)
        LOG.write('POST %s bytes=%d\n' % (self.path, len(raw)))
        if self.path.endswith('/chat/completions'):
            return self._send({'id': 'chatcmpl-stub', 'object': 'chat.completion', 'created': 0,
                               'model': 'stub-chat-a', 'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'ok'}, 'finish_reason': 'stop'}],
                               'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}})
        return self._send({'error': {'message': 'not found'}}, 404)
if __name__ == '__main__':
    srv = ThreadingHTTPServer(('127.0.0.1', int(sys.argv[1])), H)
    srv.serve_forever()
