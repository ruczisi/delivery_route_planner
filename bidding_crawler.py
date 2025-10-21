from flask import Blueprint, request, jsonify, render_template
import sqlite3, time, threading, os
from biding_data import BiddingCrawler

bidding_crawler_bp = Blueprint('bidding_crawler', __name__)

@bidding_crawler_bp.route('/bidding-crawler')
def bidding_crawler_page():
    return render_template('bidding-crawler.html')

crawl_tasks = {}

@bidding_crawler_bp.route('/api/bidding-crawl', methods=['POST'])
def api_bidding_crawl():
    crawl_id = str(int(time.time()*1000))
    crawl_tasks[crawl_id] = {'progress': '任务启动', 'finished': False, 'results': []}
    def run_crawl():
        crawler = BiddingCrawler()
        crawler.init_db()
        try:
            crawl_tasks[crawl_id]['progress'] = '正在爬取...'
            crawler.crawl()
            crawl_tasks[crawl_id]['progress'] = '正在整理结果...'
            crawler.save_to_csv()
            crawl_tasks[crawl_id]['results'] = crawler.results
            crawl_tasks[crawl_id]['progress'] = '查询完成'
            crawl_tasks[crawl_id]['finished'] = True
        except Exception as e:
            crawl_tasks[crawl_id]['progress'] = f'任务失败: {e}'
            crawl_tasks[crawl_id]['finished'] = True
        finally:
            crawler.close_db()
    threading.Thread(target=run_crawl).start()
    return jsonify({'crawl_id': crawl_id})

@bidding_crawler_bp.route('/api/bidding-crawl-progress')
def api_bidding_crawl_progress():
    crawl_id = request.args.get('crawl_id')
    task = crawl_tasks.get(crawl_id)
    if not task:
        return jsonify({'progress': '无此任务', 'finished': True, 'results': []})
    return jsonify({'progress': task['progress'], 'finished': task['finished'], 'results': task['results']})

@bidding_crawler_bp.route('/api/bidding-crawl-history')
def api_bidding_crawl_history():
    crawler = BiddingCrawler()
    keywords_list = crawler.keywords
    crawler.init_db()
    start_date = request.args.get('start_date', '').strip()
    end_date = request.args.get('end_date', '').strip()
    try:
        cursor = crawler.conn.cursor()
        keyword_condition = ' OR '.join([f'title LIKE "%{kw}%"' for kw in keywords_list])
        time_condition = ''
        if start_date and end_date:
            time_condition = f'publish_time BETWEEN "{start_date}" AND "{end_date}"'
        elif start_date:
            time_condition = f'publish_time >= "{start_date}"'
        elif end_date:
            time_condition = f'publish_time <= "{end_date}"'
        sql = f'SELECT title, publish_time, content, attachments, link FROM bidding WHERE content IS NOT NULL AND content != "" AND ({keyword_condition})'
        if time_condition:
            sql += f' AND {time_condition}'
        sql += ' ORDER BY publish_time DESC LIMIT 200'
        cursor.execute(sql)
        rows = cursor.fetchall()
        results = []
        for row in rows:
            results.append({
                '标题': row[0],
                '发布时间': row[1],
                '正文内容': row[2],
                '附件链接': row[3],
                '原始链接': row[4]
            })
        return jsonify({'results': results})
    finally:
        crawler.close_db()
