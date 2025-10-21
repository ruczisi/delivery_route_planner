from flask import Blueprint, request, jsonify, render_template, redirect, url_for
import pandas as pd, numpy as np, sqlite3, os, json, requests, re
import akshare as ak
import time
import base64
from openai import OpenAI
import subprocess
import shutil
from datetime import datetime, timedelta
import threading

IMG_ROOT = 'static/cjzc_images'
API_KEY_FILE = 'config_api_keys.json'
API_KEY_LOCK = threading.Lock()

# 定期清理图片文件夹（只保留最近7天）
def clean_old_images():
    today = datetime.today().date()
    for folder in os.listdir(IMG_ROOT):
        folder_path = os.path.join(IMG_ROOT, folder)
        try:
            folder_date = datetime.strptime(folder, '%Y-%m-%d').date()
            if (today - folder_date).days > 7:
                shutil.rmtree(folder_path)
        except Exception:
            continue

def get_image_base64_and_type(url, date_str):
    # 按日期分类保存
    folder = os.path.join(IMG_ROOT, date_str)
    os.makedirs(folder, exist_ok=True)
    # 文件名用图片url hash
    import hashlib
    img_hash = hashlib.md5(url.encode('utf-8')).hexdigest()
    img_path = os.path.join(folder, f'{img_hash}.img')
    # 用 curl 下载图片
    curl_cmd = f'curl -L "{url}" -o "{img_path}" --referer "https://www.eastmoney.com/"'
    try:
        subprocess.run(curl_cmd, shell=True, check=True)
        with open(img_path, 'rb') as f:
            img_bytes = f.read()
            # 判断类型
            if img_bytes[:2] == b'\xff\xd8':
                img_type = 'jpeg'
            elif img_bytes[:8].startswith(b'\x89PNG'):
                img_type = 'png'
            else:
                print(f'图片类型不支持或无法识别，已跳过: {url}')
                return None, None
            if not img_bytes or len(img_bytes) < 100:
                print(f'图片内容异常，已跳过: {url}')
                return None, None
            img_base64 = base64.b64encode(img_bytes).decode('utf-8')
            return img_base64, img_type
    except Exception as e:
        print(f'curl下载图片失败: {url}, 错误: {e}')
        return None, None

# 在财经早餐分析主流程调用前定期清理图片
clean_old_images()

invest_assistant_bp = Blueprint('invest_assistant', __name__)

@invest_assistant_bp.route('/invest-assistant')
def invest_assistant_entry():
    # 首页访问投资助手时默认跳转到财经早餐分析页面
    return redirect(url_for('invest_assistant.cjzc_analysis_page'))

@invest_assistant_bp.route('/invest-assistant/cjzc')
def cjzc_analysis_page():
    return render_template('cjzc-analysis.html')

@invest_assistant_bp.route('/invest-assistant/stock')
def stock_analysis_page():
    return render_template('stock-analysis-new.html')

@invest_assistant_bp.route('/invest-assistant/stock-analysis', methods=['POST'])
def stock_analysis():
    data = request.json
    code = data.get('code', '').strip()
    if not code:
        return jsonify({'error': '未输入股票代码'}), 400
    end_date = datetime.now().strftime('%Y%m%d')
    start_date = (datetime.now() - timedelta(days=365*10)).strftime('%Y%m%d')
    result = {}
    errors = []
    def get_hist():
        try:
            df = ak.stock_zh_a_hist(symbol=code, period='daily', start_date=start_date, end_date=end_date, adjust='qfq')
            result['hist_df'] = df
        except Exception as e:
            errors.append(f'行情数据异常: {e}')
    def get_fund_flow():
        try:
            market = "sh" if code.startswith('6') else ("sz" if code.startswith(('0', '3')) else "")
            fund_flow = ak.stock_individual_fund_flow(stock=code,market=market)
            result['fund_flow'] = fund_flow
        except Exception as e:
            errors.append(f'资金流向异常: {e}')
    def get_tick():
        try:
            code_with_prefix = code
            if not code.startswith(('sh', 'sz')):
                if code.startswith('6'):
                    code_with_prefix = 'sh' + code
                elif code.startswith(('0', '3')):
                    code_with_prefix = 'sz' + code
            tick_df = ak.stock_zh_a_tick_tx_js(symbol=code_with_prefix)
            result['tick_df'] = tick_df
        except Exception as e:
            errors.append(f'分笔数据异常: {e}')
    def get_qgqp():
        try:
            df_jgcyd = ak.stock_comment_detail_zlkp_jgcyd_em(symbol=code)
            df_lspf = ak.stock_comment_detail_zhpj_lspf_em(symbol=code)
            df_focus = ak.stock_comment_detail_scrd_focus_em(symbol=code)
            result['df_jgcyd'] = df_jgcyd
            result['df_lspf'] = df_lspf
            result['df_focus'] = df_focus
        except Exception as e:
            errors.append(f'千股千评异常: {e}')
    # 多线程并行获取数据
    threads = [
        threading.Thread(target=get_hist),
        threading.Thread(target=get_fund_flow),
        threading.Thread(target=get_tick),
        threading.Thread(target=get_qgqp)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # ...后续数据处理逻辑，使用result中的数据... 
    try:
        # 1. 行情与周期分析
        df = result.get('hist_df')
        if df is None or df.empty:
            return jsonify({'error': '未查到该股票行情数据'})
        stock_name = df['名称'][0] if '名称' in df.columns else code
        close_col = '收盘' if '收盘' in df.columns else ('收盘价' if '收盘价' in df.columns else None)
        open_col = '开盘' if '开盘' in df.columns else ('开盘价' if '开盘价' in df.columns else None)
        if not close_col or not open_col:
            return jsonify({'error': '行情数据字段异常'})
        date_col = '日期' if '日期' in df.columns else ('date' if 'date' in df.columns else None)
        if not date_col:
            return jsonify({'error': '行情数据字段异常（缺少日期字段）'})
        df['date'] = pd.to_datetime(df[date_col])
        df['year'] = df['date'].dt.year
        df['month_num'] = df['date'].dt.month
        month_stats = []
        grouped = df.groupby(['year', 'month_num'])
        for (year, m), month_df in grouped:
            if month_df.empty:
                continue
            first_open = float(month_df.iloc[0][open_col])
            last_close = float(month_df.iloc[-1][close_col])
            month_gain = (last_close - first_open) / first_open if first_open else 0
            month_stats.append({
                'year': int(year),
                'month': f'{m}月',
                'month_num': m,
                '月涨幅': month_gain
            })
        month_avg_stats = []
        for m in range(1, 13):
            month_gains = [stat['月涨幅'] for stat in month_stats if stat['month_num'] == m]
            total_years = len(month_gains)
            if month_gains:
                q1 = np.percentile(month_gains, 25)
                q3 = np.percentile(month_gains, 75)
                iqr = q3 - q1
                lower = q1 - 1.5 * iqr
                upper = q3 + 1.5 * iqr
                filtered_gains = [g for g in month_gains if lower <= g <= upper]
                avg_gain = float(np.mean(filtered_gains)) if filtered_gains else float(np.mean(month_gains))
                up_count = sum(1 for g in month_gains if g > 0)
                down_count = sum(1 for g in month_gains if g < 0)
                up_ratio = up_count / total_years if total_years > 0 else 0
            else:
                avg_gain = 0
                up_count = 0
                down_count = 0
                up_ratio = 0
            month_avg_stats.append({
                'month': f'{m}月',
                '平均月涨幅': avg_gain,
                '上涨次数': up_count,
                '下跌次数': down_count,
                '上涨比例': up_ratio
            })
        df['ma90'] = df[close_col].rolling(window=90).mean()
        line_data = [{'date': d.strftime('%Y-%m-%d'), 'ma90': float(m90) if not pd.isna(m90) else None} for d, m90 in zip(df['date'], df['ma90'])]
        # 只取最近30天的m90趋势数据
        if line_data:
            recent_dates = set([d['date'] for d in line_data[-30:]])
            line_data_recent = [d for d in line_data if d['date'] in recent_dates]
        else:
            line_data_recent = []
        try:
            info = ak.stock_info_a_code_name()
            name_row = info[info['code'] == code]
            stock_name = name_row['name'].values[0] if not name_row.empty else stock_name
        except Exception:
            pass
        # 2. 主力资金流向分析
        fund_flow = result.get('fund_flow')
        fund_flow_trend = []
        fund_flow_ratio = []
        if fund_flow is not None and not fund_flow.empty:
            fund_flow = fund_flow.tail(7)[::-1]
            for _, row in fund_flow.iterrows():
                fund_flow_trend.append({
                    'date': str(row['日期']),
                    '主力净额': row['主力净流入-净额'],
                    '超大单净额': row['超大单净流入-净额'],
                    '大单净额': row['大单净流入-净额'],
                    '中单净额': row['中单净流入-净额'],
                    '小单净额': row['小单净流入-净额']
                })
                fund_flow_ratio.append({
                    'date': str(row['日期']),
                    '主力净流入占比': row['主力净流入-净占比']
                })
        # 3. 分笔数据分析
        tick_df = result.get('tick_df')
        tick_volume_by_price = {}
        if tick_df is not None and not tick_df.empty:
            # 自动适配分笔数据字段名，优先选“成交价格”，否则选“价格”
            price_col = None
            for col in tick_df.columns:
                if '成交价格' in col:
                    price_col = col
                    break
            if not price_col:
                for col in tick_df.columns:
                    if '价格' in col:
                        price_col = col
                        break
            vol_col = None
            type_col = None
            for col in tick_df.columns:
                if '成交量' in col:
                    vol_col = col
                if '性质' in col or '类型' in col:
                    type_col = col
            if price_col and vol_col and type_col:
                for _, row in tick_df.iterrows():
                    price = row[price_col]
                    vol = row[vol_col]
                    type_ = row[type_col]
                    if price is None or vol is None or type_ is None or pd.isna(price) or pd.isna(vol) or pd.isna(type_):
                        continue
                    try:
                        price_val = float(price)
                    except Exception:
                        continue
                    if price_val <= 0 or price_val > 10000:  # 可根据实际股票价格区间调整
                        continue
                    if price_val not in tick_volume_by_price:
                        tick_volume_by_price[price_val] = {'买盘': 0, '卖盘': 0, '中性盘': 0}
                    if type_ in tick_volume_by_price[price_val]:
                        tick_volume_by_price[price_val][type_] += vol
                    else:
                        tick_volume_by_price[price_val]['中性盘'] += vol  # 未知类型归为中性盘
                tick_volume_by_price = [
                    {'price': p, '买盘': v['买盘'], '卖盘': v['卖盘'], '中性盘': v['中性盘']} for p, v in sorted(tick_volume_by_price.items())
                ]
            else:
                tick_volume_by_price = []
        else:
            tick_volume_by_price = []
        # 4. 千股千评相关数据（最近一周）
        qgqp_jgcyd = []
        qgqp_lspf = []
        qgqp_focus = []
        df_jgcyd = result.get('df_jgcyd')
        df_lspf = result.get('df_lspf')
        df_focus = result.get('df_focus')
        if df_jgcyd is not None and not df_jgcyd.empty:
            qgqp_jgcyd = [
                {'date': str(row['交易日']), '机构参与度(%)': float(row['机构参与度'])}
                for _, row in df_jgcyd.tail(7).iterrows()
            ]
        if df_lspf is not None and not df_lspf.empty:
            qgqp_lspf = [
                {'date': str(row['交易日']), '历史评分': float(row['评分'])}
                for _, row in df_lspf.tail(7).iterrows()
            ]
        if df_focus is not None and not df_focus.empty:
            qgqp_focus = [
                {'date': str(row['交易日']), '用户关注指数': float(row['用户关注指数'])}
                for _, row in df_focus.tail(7).iterrows()
            ]
        # 合并千股千评数据，按日期聚合
        qgqp_detail = []
        for i in range(7):
            item = {}
            if i < len(qgqp_jgcyd):
                item.update(qgqp_jgcyd[i])
            if i < len(qgqp_lspf):
                item.update(qgqp_lspf[i])
            if i < len(qgqp_focus):
                item.update(qgqp_focus[i])
            if item:
                qgqp_detail.append(item)
        # 4. AI大模型分析（合并千股千评数据）
        from config import QWEN_VL_API_KEY
        from openai import OpenAI
        from openai.types.chat import ChatCompletionUserMessageParam
        client = OpenAI(
            base_url='https://api-inference.modelscope.cn/v1',
            api_key=QWEN_VL_API_KEY,
        )
        # 修正：将所有 date 类型转为字符串，避免 json.dumps 报错
        fund_flow_trend_short = fund_flow_trend[:3] if fund_flow_trend else []
        fund_flow_ratio_short = fund_flow_ratio[:3] if fund_flow_ratio else []
        tick_volume_by_price_short = tick_volume_by_price[:10] if tick_volume_by_price else []
        ai_data = {
            'code': code,
            'name': stock_name,
            'trend_line': line_data_recent,  # 只取最近30天
            'month_stats': month_avg_stats[-3:] if month_avg_stats else [],
            'fund_flow_trend': fund_flow_trend_short,
            'fund_flow_ratio': fund_flow_ratio_short,
            'tick_volume_by_price': tick_volume_by_price_short,
            'qgqp_detail': qgqp_detail
        }
        ai_prompt = (
            "你是一名专业股票分析师。请结合以下数据（包括行情、周期统计、主力资金流向、分笔成交量、千股千评等），对该股票进行分析，并给出投资建议。请重点关注资金流向、成交量分布、趋势变化和千股千评指标，结论和建议不超过500字，面向投资者，内容务必具体、有参考价值。数据如下：\n" +
            json.dumps(ai_data, ensure_ascii=False)
        )
        messages = [
            ChatCompletionUserMessageParam(role='user', content=ai_prompt)
        ]
        try:
            response = client.chat.completions.create(
                model='Qwen/Qwen2.5-VL-72B-Instruct',
                messages=messages,
                stream=False
            )
            ai_text = None
            if response.choices and response.choices[0].message and response.choices[0].message.content:
                ai_text = response.choices[0].message.content
            ai_advice = ai_text if ai_text else 'AI未返回分析结果'
        except Exception as e:
            ai_advice = f'AI分析失败：{e}'
        return jsonify({
            'code': code,
            'name': stock_name,
            'trend_line': line_data,
            'month_stats': month_avg_stats,
            'fund_flow_trend': fund_flow_trend,
            'fund_flow_ratio': fund_flow_ratio,
            'tick_volume_by_price': tick_volume_by_price,
            'ai_advice': ai_advice,
            'qgqp_detail': qgqp_detail
        })
    except Exception as e:
        return jsonify({'error': str(e)})
    
    

# 财经早餐市场指标数据库表结构和工具函数
CJZC_DB_PATH = 'cjzc_market_index.db'
CJZC_TABLE = '''CREATE TABLE IF NOT EXISTS cjzc_market_index (
    date TEXT PRIMARY KEY,
    a50 REAL,
    sp500 REAL,
    nasdaq REAL,
    dow REAL,
    hsi REAL,
    cnyusd REAL,
    us10y REAL,
    summary TEXT
)'''

def init_cjzc_db():
    conn = sqlite3.connect(CJZC_DB_PATH)
    conn.execute(CJZC_TABLE)
    conn.commit()
    return conn

def save_cjzc_index(date, data):
    conn = init_cjzc_db()
    cur = conn.cursor()
    cur.execute('REPLACE INTO cjzc_market_index (date, a50, sp500, nasdaq, dow, hsi, cnyusd, us10y, summary) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (date, data.get('a50'), data.get('sp500'), data.get('nasdaq'), data.get('dow'), data.get('hsi'), data.get('cnyusd'), data.get('us10y'), data.get('summary')))
    conn.commit()
    conn.close()

def get_cjzc_index(date):
    conn = init_cjzc_db()
    cur = conn.cursor()
    cur.execute('SELECT * FROM cjzc_market_index WHERE date=?', (date,))
    row = cur.fetchone()
    conn.close()
    return row

def get_cjzc_index_range(start_date, end_date):
    conn = sqlite3.connect(CJZC_DB_PATH)
    cur = conn.cursor()
    cur.execute('SELECT * FROM cjzc_market_index WHERE date>=? AND date<=? ORDER BY date ASC', (start_date, end_date))
    rows = cur.fetchall()
    conn.close()
    return rows

@invest_assistant_bp.route('/invest-assistant/cjzc-analysis', methods=['POST'])
def cjzc_analysis():
    import datetime, time, sqlite3, requests, pandas as pd
    try:
        # 确保数据库表已创建
        conn = sqlite3.connect(CJZC_DB_PATH)
        conn.execute('''CREATE TABLE IF NOT EXISTS cjzc_market_index (
            date TEXT PRIMARY KEY,
            a50 REAL,
            dow REAL,
            nasdaq REAL,
            sp500 REAL,
            hsi REAL,
            cny REAL,
            us10y REAL,
            summary TEXT
        )''')
        conn.commit()
        conn.close()
        INDICATORS = [
            '富时中国A50指数期货', '道琼斯指数', '纳斯达克指数', '标普500指数',
            '恒生指数', '人民币汇率', '美债10年收益率'
        ]
        start_date = datetime.date(2025, 9, 1)
        today = datetime.date.today()
        try:
            cjzc_df = ak.stock_info_cjzc_em()
            cjzc_df['date'] = pd.to_datetime(cjzc_df['发布时间']).dt.date
            cjzc_df = cjzc_df[cjzc_df['date'] >= start_date]
            cjzc_df = cjzc_df.sort_values('date')
        except Exception as e:
            return jsonify({'error': f'财经早餐链接获取失败: {e}'})
        def get_saved_dates():
            conn = sqlite3.connect(CJZC_DB_PATH)
            cursor = conn.cursor()
            cursor.execute('SELECT date FROM cjzc_market_index')
            rows = cursor.fetchall()
            conn.close()
            return set(str(r[0]).strip() for r in rows if r[0] and str(r[0]).strip())
        saved_dates = get_saved_dates()
        def fetch_cjzc_content(url):
            try:
                resp = requests.get(url, timeout=10)
                resp.encoding = resp.apparent_encoding
                html = resp.text
                import re
                match = re.search(r'<div[^>]*class=["\']txtinfos["\'][^>]*id=["\']ContentBody["\'][^>]*>([\s\S]*?)</div>', html)
                if match:
                    content_html = match.group(1)
                    text = re.sub(r'<[^>]+>', '', content_html).strip()
                    img_urls = re.findall(r'<img[^>]+src=["\']([^"\'>]+)["\']', content_html)
                else:
                    paragraphs = re.findall(r'<p[^>]*>(.*?)</p>', html, re.S)
                    text = '\n'.join([re.sub(r'<[^>]+>', '', p).strip() for p in paragraphs if p.strip()])
                    img_urls = re.findall(r'<img[^>]+src=["\']([^"\'>]+)["\']', html)
                return {'text': text if text else html, 'image_urls': img_urls}
            except Exception:
                return {'text': '', 'image_urls': []}
        def filter_valid_image_urls(image_urls):
            valid_urls = []
            headers = {'User-Agent': 'Mozilla/5.0'}
            for url in image_urls:
                try:
                    resp = requests.head(url, headers=headers, timeout=5)
                    if resp.status_code == 200 and resp.headers.get('Content-Type', '').startswith('image/'):
                        valid_urls.append(url)
                except Exception:
                    continue
            return valid_urls
        def ai_extract_summary_and_indicators(text, image_urls, date_str):
            prompt = (
                "你是一名专业财经分析师。请结合以下财经早餐正文和配图内容，完成两项任务：\n"
                "1. 用不超过500字，面向投资者，提炼出最重要、最可能影响行情的简讯摘要，字段名为 summary。\n"
                "2. 从内容和图片中提取如下重要市场指标，字段名必须严格如下（如有缺失则留空）：\n"
                "a50（富时中国A50指数期货）、dow（道琼斯指数）、nasdaq（纳斯达克指数）、sp500（标普500指数）、hsi（恒生指数）、cny（人民币汇率）、us10y（美债10年收益率）。\n"
                "请以如下 JSON 格式输出：\n"
                "{\"summary\":..., \"a50\":..., \"dow\":..., \"nasdaq\":..., \"sp500\":..., \"hsi\":..., \"cny\":..., \"us10y\":...}。\n"
                "正文如下：\n"
                f"{text}"
            )
            from config import QWEN_VL_API_KEY
            client = OpenAI(
                base_url='https://api-inference.modelscope.cn/v1',
                api_key=QWEN_VL_API_KEY,
            )
            image_contents = []
            for url in image_urls:
                img_base64, img_type = get_image_base64_and_type(url, date_str)
                if img_base64 and img_type:
                    image_contents.append({
                        'type': 'image_url',
                        'image_url': {'url': f'data:image/{img_type};base64,{img_base64}'}
                    })
            messages = [
                {
                    'role': 'user',
                    'content': [
                        {'type': 'text', 'text': prompt},
                        *image_contents
                    ],
                }
            ]
            try:
                response = client.chat.completions.create(model='Qwen/Qwen2.5-VL-72B-Instruct',messages=messages,stream=False)
                ai_text = response.choices[0].message.content if response.choices and response.choices[0].message else None
                import re, json
                match = re.search(r'\{[\s\S]*\}', ai_text)
                if match:
                    data = json.loads(match.group())
                    for k in ['summary','a50','dow','nasdaq','sp500','hsi','cny','us10y']:
                        if k not in data:
                            data[k] = ''
                    if len(data['summary']) > 500:
                        data['summary'] = data['summary'][:500]
                    return data
                else:
                    return {'summary': '', 'a50': '', 'dow': '', 'nasdaq': '', 'sp500': '', 'hsi': '', 'cny': '', 'us10y': ''}
            except Exception as e:
                print('Qwen-VL云API error:', e)
                return {'summary': '', 'a50': '', 'dow': '', 'nasdaq': '', 'sp500': '', 'hsi': '', 'cny': '', 'us10y': ''}
        def save_index_row(date, ai_data):
            conn = sqlite3.connect(CJZC_DB_PATH)
            cursor = conn.cursor()
            cursor.execute('''INSERT OR REPLACE INTO cjzc_market_index (date, a50, dow, nasdaq, sp500, hsi, cny, us10y, summary) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (date, ai_data['a50'], ai_data['dow'], ai_data['nasdaq'], ai_data['sp500'], ai_data['hsi'], ai_data['cny'], ai_data['us10y'], ai_data['summary']))
            conn.commit()
            conn.close()
        for _, row in cjzc_df.iterrows():
            date_str = row['date'].strftime('%Y-%m-%d')
            if date_str not in saved_dates:
                url = row['链接']
                content_dict = fetch_cjzc_content(url)
                ai_data = ai_extract_summary_and_indicators(content_dict['text'], content_dict['image_urls'], date_str)
                save_index_row(date_str, ai_data)
                time.sleep(3)
        def get_index_range(start, end):
            conn = sqlite3.connect(CJZC_DB_PATH)
            cursor = conn.cursor()
            cursor.execute('SELECT date, a50, dow, nasdaq, sp500, hsi, cny, us10y,summary FROM cjzc_market_index WHERE date BETWEEN ? AND ? ORDER BY date ASC', (start, end))
            rows = cursor.fetchall()
            conn.close()
            return rows
        week_start = (today - datetime.timedelta(days=6)).strftime('%Y-%m-%d')
        week_end = today.strftime('%Y-%m-%d')
        week_rows = get_index_range(week_start, week_end)
        if not week_rows:
            return jsonify({'error': '暂无有效财经早餐数据'})
        table_data = []
        chart_data = {k: [] for k in ['a50','dow','nasdaq','sp500','hsi','cny','us10y']}
        summary_list = []
        date_list = []
        minmax = {k: {'min': float('inf'), 'max': float('-inf')} for k in chart_data}
        for r in week_rows:
            date = r[0]
            date_list.append(date)
            def safe_val(v):
                if v is None or v == '' or (isinstance(v, float) and (pd.isna(v) or v != v)):
                    return None
                return v
            table_data.append({
                'date': date,
                'a50': safe_val(r[1]), 'dow': safe_val(r[2]), 'nasdaq': safe_val(r[3]), 'sp500': safe_val(r[4]), 'hsi': safe_val(r[5]), 'cny': safe_val(r[6]), 'us10y': safe_val(r[7]), 'summary': r[8] or ''
            })
            summary_list.append({'date': date, 'summary': r[8] or ''})
            for i, k in enumerate(['a50','dow','nasdaq','sp500','hsi','cny','us10y']):
                v = safe_val(r[i+1])
                chart_data[k].append({'date': date, 'value': v})
        def safe_float(val):
            if val is None or val == '':
                return None
            if isinstance(val, str):
                safe_val = val.replace('%', '').replace(',', '').strip()
                try:
                    if '%' in val:
                        f = float(safe_val)
                        return f/100 if abs(f) > 1 else f
                    return float(safe_val)
                except Exception:
                    return None
            try:
                return float(val)
            except Exception:
                return None
        for k in list(chart_data.keys()):
            values = []
            if k == 'us10y':
                for item in chart_data[k]:
                    v = item['value']
                    fv = safe_float(v)
                    item['value_float'] = fv
                    if fv is not None:
                        values.append(fv)
            else:
                for item in chart_data[k]:
                    fv = safe_float(item['value'])
                    if fv is not None:
                        values.append(fv)
            if values:
                min_v = min(values)
                max_v = max(values)
            else:
                min_v = None
                max_v = None
            if min_v is not None and max_v is not None and min_v != max_v:
                delta = (max_v - min_v) * 0.1
                if delta < 0.001:
                    delta = 0.01 * max(abs(min_v), abs(max_v), 1)
                minmax[k]['min'] = min_v - delta
                minmax[k]['max'] = max_v + delta
            else:
                minmax[k]['min'] = min_v if min_v is not None else 0.0
                minmax[k]['max'] = max_v if max_v is not None else 0.0
            chart_data[k+'_minmax'] = minmax[k]
            chart_data[k+'_dates'] = date_list
        latest_summary = summary_list[-1] if summary_list else {}
        return jsonify({
            'table': table_data,
            'charts': chart_data,
            'indicators': INDICATORS,
            'summary': latest_summary['summary'] if latest_summary else '',
            'dates': date_list
        })
    except Exception as e:
        return jsonify({'error': f'财经早餐分析异常: {str(e)}'})

def load_api_keys():
    if not os.path.exists(API_KEY_FILE):
        # 默认从config.py读取初始配置
        from config import AMAP_KEY, QWEN_VL_API_KEY
        return {
            'AMAP_KEY': AMAP_KEY,
            'QWEN_VL_API_KEY': QWEN_VL_API_KEY
        }
    try:
        with open(API_KEY_FILE, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {'AMAP_KEY': '', 'QWEN_VL_API_KEY': ''}

def save_api_keys(data):
    with API_KEY_LOCK:
        with open(API_KEY_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

@invest_assistant_bp.route('/invest-assistant/get-api-keys', methods=['GET'])
def get_api_keys():
    keys = load_api_keys()
    return jsonify(keys)

@invest_assistant_bp.route('/invest-assistant/set-api-keys', methods=['POST'])
def set_api_keys():
    data = request.json or {}
    amap_key = data.get('AMAP_KEY', '').strip()
    qwen_key = data.get('QWEN_VL_API_KEY', '').strip()
    save_api_keys({'AMAP_KEY': amap_key, 'QWEN_VL_API_KEY': qwen_key})
    return jsonify({'success': True})

@invest_assistant_bp.route('/invest-assistant/api-key-manage')
def api_key_manage_page():
    return render_template('api-key-manage.html')
