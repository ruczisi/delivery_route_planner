from flask import Flask, render_template, jsonify
import os
from config import AMAP_KEY, QWEN_VL_API_KEY
from invest_assistant import invest_assistant_bp
from route_planner import route_planner_bp
from bidding_crawler import bidding_crawler_bp

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['ALLOWED_EXTENSIONS'] = {'xlsx', 'csv'}
app.config['AMAP_KEY'] = AMAP_KEY
app.config['QWEN_VL_API_KEY'] = QWEN_VL_API_KEY

# 注册各微应用蓝图
app.register_blueprint(invest_assistant_bp)
app.register_blueprint(route_planner_bp)
app.register_blueprint(bidding_crawler_bp)

if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])

@app.route('/api/amap-key')
def get_amap_key():
    """返回高德地图API密钥"""
    return jsonify({'key': app.config['AMAP_KEY']})

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/route-planner')
def route_planner():
    return render_template('route-planner.html')

@app.route('/bidding-crawler')
def bidding_crawler():
    return render_template('bidding-crawler.html')

@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')



if __name__ == '__main__':
    app.run(debug=True)