import requests
from bs4 import BeautifulSoup
import pandas as pd
import csv
import random
import time
import sqlite3

class BiddingCrawler:
    def __init__(self):
        # 请求头，模拟浏览器访问
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        }
        # 关键词列表
        self.keywords = ['交投物流', '交投供应链']
        # 存储结果的列表
        self.results = []
        # CSV 文件路径
        self.csv_file = 'bidding_results.csv'
        # 基础 URL，用于处理相对路径
        self.base_url = 'https://jthg.zcjb.com.cn/cms/jthg/webfile'
        # 数据库连接
        self.conn = None
        self.cursor = None

    def init_db(self):
        """初始化数据库和表"""
        self.conn = sqlite3.connect('bidding_data.db')
        self.cursor = self.conn.cursor()
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS bidding (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT,
                publish_time TEXT,
                content TEXT,
                attachments TEXT,
                link TEXT UNIQUE
            )
        ''')
        self.cursor.execute('''
            CREATE TABLE IF NOT EXISTS query_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                query_time TEXT
            )
        ''')
        self.conn.commit()

    def close_db(self):
        """关闭数据库连接"""
        if self.conn:
            self.conn.close()

    def record_exists(self, link):
        """判断记录是否已存在"""
        self.cursor.execute('SELECT 1 FROM bidding WHERE link=?', (link,))
        return self.cursor.fetchone() is not None

    def insert_record(self, title, publish_time, content, attachments, link):
        """插入新记录（只要标题+发布时间+链接不重复就插入）"""
        try:
            self.cursor.execute(
                'SELECT 1 FROM bidding WHERE title=? AND publish_time=? AND link=?',
                (title, publish_time, link)
            )
            exists = self.cursor.fetchone()
            if not exists:
                self.cursor.execute(
                    'INSERT INTO bidding (title, publish_time, content, attachments, link) VALUES (?, ?, ?, ?, ?)',
                    (title, publish_time, content, attachments, link)
                )
                self.conn.commit()
        except Exception as e:
            print(f"插入数据库失败: {e}")

    def get_latest_publish_time(self):
        """获取数据库中最新的发布时间"""
        self.cursor.execute('SELECT MAX(publish_time) FROM bidding')
        result = self.cursor.fetchone()
        return result[0] if result and result[0] else None

    def get_soup(self, url):
        """获取网页内容并解析"""
        try:
            response = requests.get(url, headers=self.headers, timeout=10)
            response.raise_for_status()  # 检查请求是否成功
            response.encoding = response.apparent_encoding  # 自动检测编码
            return BeautifulSoup(response.text, 'html.parser')
        except Exception as e:
            print(f"请求错误: {e}, URL: {url}")
            return None

    def should_process(self, title):
        """判断是否包含关键词"""
        if any(keyword in title for keyword in self.keywords):
            return True
        return False

    def parse_detail_page(self, url):
        """解析详情页面，提取标题、发布时间、正文内容和附件链接"""
        print(f"正在解析详情页: {url}")
        soup = self.get_soup(url)
        if not soup:
            return None, None, None, None

        # 提取标题
        title_element = soup.find('h3')
        title = title_element.get_text(strip=True) if title_element else ''

        # 提取发布时间
        time_element = soup.find('div', class_='content').find('p').find_all('span')[0]
        publish_time = time_element.get_text(strip=True).replace('发布时间：', '') if time_element else ''

        # 提取正文内容
        content_div = soup.find('div', class_='content-main')
        content = content_div.get_text(strip=True) if content_div else ''

        # 提取附件链接
        attachments = []
        if content_div:
            for a in content_div.find_all('a', href=True):
                href = a['href']
                # 处理相对路径
                if href.startswith('/'):
                    href = self.base_url + href
                # 检查是否是附件
                if any(ext in href.lower() for ext in ['.pdf', '.doc', '.docx', '.xls', '.xlsx', '.rar', '.zip']):
                    attachments.append(href)

        return title, publish_time, content, attachments

    def log_query_time(self, query_time):
        """记录本次查询时间"""
        self.cursor.execute('''CREATE TABLE IF NOT EXISTS query_log (id INTEGER PRIMARY KEY AUTOINCREMENT, query_time TEXT)''')
        self.cursor.execute('INSERT INTO query_log (query_time) VALUES (?)', (query_time,))
        self.conn.commit()

    def get_last_query_time(self):
        """获取上一次查询时间"""
        self.cursor.execute('''SELECT query_time FROM query_log ORDER BY id DESC LIMIT 1''')
        result = self.cursor.fetchone()
        return result[0] if result else None

    def crawl(self):
        """通过接口爬取主函数，所有查询结果都入库，记录查询时间，关键词匹配才采详情和保存csv"""
        self.init_db()  # 初始化数据库
        print("开始通过接口爬取招标信息...")
        url = "https://jthg.zcjb.com.cn/cms/api/dynamicData/queryContentPage"
        last_query_time = self.get_last_query_time()
        print(f"上一次查询时间: {last_query_time}")
        page_no = 1
        page_size = 50
        now_time = time.strftime('%Y-%m-%d %H:%M:%S')
        stop_count = 0  # 连续遇到已采集数据的次数
        while True:
            payload = {
                "pageNo": page_no,
                "pageSize": page_size,
                "dto": {
                    "siteId": "750",
                    "publishDate":"",
                    "publishEndDate": "",
                    "categoryId": "7077,7080,7078,7136,7079,7096",
                    # 不再传publishDate，全部采集后本地判断
                }
            }
            try:
                response = requests.post(url, json=payload, headers={
                    'Content-Type': 'application/json;charset=UTF-8',
                    'User-Agent': self.headers['User-Agent'],
                    'Accept': 'application/json'
                }, timeout=10)
                response.raise_for_status()
                print(response.text)  # 打印响应内容以便调试
                if response.status_code != 200:
                    print(f"请求失败，状态码: {response.status_code}")
                data = response.json()
            except Exception as e:
                print(f"接口请求失败: {e}")
                break
            rows = data.get('res', {}).get('rows', [])
            print(f"第{page_no}页返回 {len(rows)} 条数据")
            for item in rows:
                title = item.get('title', '')
                link = self.base_url + item.get('url', '')
                publish_time = item.get('publishDate', '')
                # 本地判断是否需要停止采集
                if last_query_time and publish_time < last_query_time:
                    stop_count += 1
                    print(f"遇到已采集时间({publish_time} < {last_query_time})，累计{stop_count}次")
                    if stop_count >= 2:
                        print("连续遇到已采集数据，停止采集")
                        break
                else:
                    stop_count = 0
                # 只要数据不重复（标题+发布时间+链接），就保存到数据库
                self.cursor.execute(
                    'SELECT 1 FROM bidding WHERE title=? AND publish_time=? AND link=?',
                    (title, publish_time, link)
                )
                exists = self.cursor.fetchone()
                if not exists:
                    self.insert_record(title, publish_time, '', '', link)
                # 匹配关键词才采详情并保存到csv
                if self.should_process(title):
                    print(f"匹配到新关键词: {title}")
                    detail_title, detail_publish_time, content, attachments = self.parse_detail_page(link)
                    if attachments is None:
                        attachments = []
                    self.results.append({
                        '标题': detail_title or title,
                        '发布时间': detail_publish_time or publish_time,
                        '正文内容': content,
                        '附件链接': ','.join(attachments),
                        '原始链接': link
                    })
                    # 更新数据库详情内容和附件
                    self.cursor.execute(
                        'UPDATE bidding SET title=?, publish_time=?, content=?, attachments=? WHERE link=?',
                        (detail_title or title, detail_publish_time or publish_time, content, ','.join(attachments), link)
                    )
                    self.conn.commit()
                    time.sleep(random.uniform(1, 2))
            # 如果本地判断已停止采集，则跳出循环
            if stop_count >= 2:
                break
            if len(rows) < page_size:
                break
            else:
                page_no += 1
        # 记录本次查询时间
        self.log_query_time(now_time)
        print(f"爬取完成，共找到 {len(self.results)} 条新匹配结果")

    def save_to_csv(self):
        """保存结果到 CSV 文件"""
        if not self.results:
            print("没有数据可保存")
            return

        try:
            df = pd.DataFrame(self.results)
            df.to_csv(self.csv_file, index=False, encoding='utf-8-sig')
            print(f"数据已保存到 {self.csv_file}")
        except Exception as e:
            print(f"保存 CSV 文件时出错: {e}")
            # 备选方案：使用标准库 csv
            try:
                with open(self.csv_file, 'w', newline='', encoding='utf-8-sig') as f:
                    writer = csv.DictWriter(f, fieldnames=self.results[0].keys())
                    writer.writeheader()
                    writer.writerows(self.results)
                print(f"数据已使用备选方法保存到 {self.csv_file}")
            except Exception as e2:
                print(f"备选保存方法也失败了: {e2}")


if __name__ == "__main__":
    crawler = BiddingCrawler()
    crawler.init_db()
    try:
        crawler.crawl()
        crawler.save_to_csv()
    finally:
        crawler.close_db()