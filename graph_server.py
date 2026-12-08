#!/usr/bin/env python3
import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wiki_compiler as wc
import graph_view
from flask import Flask, send_file, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)
BASE = os.path.dirname(os.path.abspath(__file__))

@app.route('/')
def index():
    g = wc.load_graph()
    out = os.path.join(BASE, 'wiki_graph.html')
    graph_view.build_html(g, 'wiki_graph.html')
    return send_file(out)

@app.route('/api/graph')
def api_graph():
    return jsonify(wc.load_graph())

@app.route('/health')
def health():
    g = wc.load_graph()
    return jsonify({'status':'ok','nodes':len(g['nodes']),'edges':len(g['edges'])})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=8767, threaded=True)
