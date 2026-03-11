"""
====================================================================================
【免责声明 / DISCLAIMER】

本脚本（以下简称"软件"）是基于 HTTP 协议的深度逆向工程成果，仅供安全研究与编程学习使用。
This software is strictly for educational and research purposes in protocol emulation and WAF testing.

1. 法律风险：请勿将本脚本用于任何破坏公平性、恶意刷票或非法牟利的行为。
2. 50份限制：阿里云 WAF 对高频自动化流量实施"动态黑洞"策略。本脚本在高频提交后会失效。
3. 责任声明：开发者不对使用本脚本产生的任何法律风险或数据丢失负责。

如果您的目标是合规开展样本收集，而不是进行协议研究，
可以自行了解 [问卷鸭](https://wjxya.cn) 这类 Human-in-the-Loop 方案作为相关方向参考。
====================================================================================
"""

import time
import uuid
import random
import requests
import logging
import re
from typing import Dict, Any, List, Tuple

# =============================================================================
# ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓ USER CONFIGURATION ZONE (用户配置区) ↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓↓
# =============================================================================

# 1. 目标问卷链接 (Target URL)
TARGET_URL = "https://www.wjx.cn/vm/Example.aspx"

# 2. 题目策略配置 (Question Strategies)
# -----------------------------------------------------------------------------
# 支持按概率随机生成答案。请在下方列表中为每道题配置策略。
# -----------------------------------------------------------------------------
QUESTION_STRATEGIES = [
    # --- 单选题 (Radio) ---
    # [示例1] 概率模式：30%选1，70%选2
    {"id": 1, "type": "radio", "options": [1, 2], "weights": [30, 70]},
    # [示例2] 固定模式：始终选1
    {"id": 2, "type": "fixed", "value": "1"},

    # --- 多选题 (Checkbox) ---
    # [示例3] 随机模式：从1/2/3/4中随机选2项
    {"id": 3, "type": "checkbox", "options": [1, 2, 3, 4], "count": 2},
    # [示例4] 固定模式：始终选1和3 (用|分隔)
    {"id": 4, "type": "fixed", "value": "1|3"},

    # --- 填空题 (Text) ---
    # [示例5] 随机模式：从库中随机选一句
    {"id": 5, "type": "text", "content": ["非常满意", "一般般", "还需要改进"]},
    # [示例6] 固定模式：始终填一样的内容
    {"id": 6, "type": "fixed", "value": "无意见"},

    # --- 矩阵/量表/排序 (Complex) ---
    # [示例7] 矩阵单选 (固定)：行1选1
    {"id": 7, "type": "fixed", "value": "1!1"},
    # [示例8] 排序题 (固定)：顺序为2->1->3
    {"id": 8, "type": "fixed", "value": "2,1,3"},
    # [示例9] 量表题 (随机)：50%选5分，50%选4分
    # 技巧：量表题本质是单选，可用 radio 类型模拟
    {"id": 9, "type": "radio", "options": [5, 4], "weights": [50, 50]},
]

# -----------------------------------------------------------------------------
# 提示：本脚本仅支持基础概率配置。
# 如果您需要：
# 1. 题目跳转逻辑 (选A跳第5题，选B跳第6题)
# 2. 互斥逻辑 (选了"以上都不是"就不能选其他)
# 3. 复杂题型 (量表、比重、排序题) 的智能生成
#
# 可自行了解 [问卷鸭](https://wjxya.cn) 这类相关方案；此处仅作中性说明，不作功能展开。
# =============================================================================

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class DataGenerator:
    """简易答案生成器"""
    @staticmethod
    def generate(strategies: List[Dict]) -> str:
        parts = []
        # 按ID排序，确保提交顺序正确
        sorted_strategies = sorted(strategies, key=lambda x: x['id'])

        for q in sorted_strategies:
            qid = str(q['id'])
            qtype = q['type']
            answer = ""

            if qtype == "radio":
                # 权重随机
                options = q.get('options', [])
                weights = q.get('weights', [1] * len(options))
                if not options: continue
                answer = str(random.choices(options, weights=weights, k=1)[0])

            elif qtype == "checkbox":
                # 随机多选
                options = q.get('options', [])
                count = q.get('count', 1)
                if not options: continue
                selected = random.sample(options, min(len(options), count))
                # 问卷星多选通常用 | 或 , 分隔，此处默认 |
                answer = "|".join(map(str, sorted(selected)))

            elif qtype == "text":
                # 随机文本
                content_list = q.get('content', [])
                if not content_list: continue
                answer = random.choice(content_list)

            elif qtype == "fixed":
                # 固定值
                answer = str(q.get('value', ''))

            if answer:
                parts.append(f"{qid}${answer}")

        return "}".join(parts)

class WJXPerfectSubmitter:
    """问卷星提交器 - WAF 绕过版 (WAF Bypass Edition)"""

    def __init__(self):
        self.sessions = requests.Session()

        # 伪造高拟真的 Chrome 139 浏览器指纹
        self.headers = {
            'Accept': 'text/plain, */*; q=0.01',
            'Accept-Encoding': 'gzip, deflate, br, zstd',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'Host': 'www.wjx.cn',
            'Origin': 'https://www.wjx.cn',
            'Pragma': 'no-cache',
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'same-origin',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36 Edg/139.0.0.0',
            'X-Requested-With': 'XMLHttpRequest',
            'sec-ch-ua': '"Not;A=Brand";v="99", "Microsoft Edge";v="139", "Chromium";v="139"',
            'sec-ch-ua-mobile': '?0',
            'sec-ch-ua-platform': '"Windows"'
        }

    def submit_survey(self, survey_url: str, submitdata: str) -> Tuple[bool, str]:
        """提交问卷主入口"""
        try:
            # 1. 提取短ID
            match = re.search(r'/vm/([a-zA-Z0-9]+)', survey_url)
            if not match: return False, "URL格式错误，未找到问卷ID"
            shortid = match.group(1)

            domain = survey_url.split('/')[2]
            self.headers['Host'] = domain
            self.headers['Origin'] = f"https://{domain}"

            logger.info(f"🚀 开始任务: {shortid}")

            content = self._establish_session_and_get_content(shortid, domain)
            if not content: return False, "无法获取问卷页面"

            params = self._extract_params(content, shortid)
            if not params: return False, "参数提取失败(可能问卷已停止或有验证码)"

            submit_params = self._build_submit_params(params)
            return self._execute_submission(domain, submit_params, submitdata)

        except Exception as e:
            logger.error(f"❌ 未知错误: {e}")
            return False, str(e)

    def _establish_session_and_get_content(self, shortid: str, domain: str) -> str:
        """
        建立会话，获取 Cookies，模拟静态资源加载
        包含绕过阿里云 WAF 的关键握手逻辑 (wu.json, um.json)
        """
        try:
            # 伪造 IP (虽然现在很多 WAF 能识别，但有比没有好)
            fake_ip = f'{random.randint(100, 200)}.{random.randint(0, 255)}.{random.randint(0, 255)}.{random.randint(0, 255)}'
            self.headers['X-Forwarded-For'] = fake_ip

            # 步骤 1: 访问主页
            url = f'https://{domain}/vm/{shortid}.aspx'
            response = self.sessions.get(url, headers=self.headers, timeout=10)

            # 步骤 2: 加载 jQuery 插件 (行为模拟)
            # 问卷星前端会加载这个 JS，不加载可能会被标记为异常
            self.sessions.get("https://image.wjx.cn/js/plugin/jquery-viewer.js?v=3219", headers=self.headers, timeout=5)

            # 步骤 3: 阿里云 WAF 握手 (核心风控绕过)
            # 这一步是模拟阿里云盾的验证流程，获取 wu.json 和 um.json 的 Token
            try:
                self.sessions.get('https://ynuf.aliapp.org/w/wu.json', headers=self.headers, timeout=5)

                # 构造 um.json 请求数据 (模拟浏览器生成的随机特征)
                rand_str = 'GwWKhOu41p50+P3j7ad9FmtEMZ/8oVHYJicCg6fbLqAkyBxQX=Rl2erUvDInzTSsN'
                random_payload = ''.join(random.choice(rand_str) for _ in range(570))

                um_data = {
                    'data': "107!" + random_payload + '==',
                    "xa": "FFFF00000000016770EE",
                    "xt": "",
                    "efy": 1
                }
                self.sessions.post('https://ynuf.aliapp.org/service/um.json', headers=self.headers, data=um_data, timeout=5)
                logger.info("✅ 阿里云 WAF 握手完成")
            except Exception as e:
                logger.warning(f"⚠️ WAF 握手部分失败(非致命): {e}")

            # 清理 IP 头 (提交时一般不带这个)
            self.headers.pop('X-Forwarded-For', None)

            return response.content.decode()
        except Exception as e:
            logger.error(f"❌ 会话建立失败: {e}")
            return ""

    def _extract_params(self, content: str, shortid: str) -> Dict[str, Any]:
        """从 HTML 源码中提取关键参数 (JS 变量解析)"""
        try:
            # 1. ktimes (模拟鼠标/触摸次数)
            ktimes = random.randint(57, 143) + int(random.random() * 286)

            # 2. jqnonce (加密盐，通常是一个 UUID)
            jqnonce_match = re.search(r"""var\s+jqnonce\s*=\s*['"]([0-9a-f-]{36})['"]""", content, re.IGNORECASE)
            # 备用正则：直接匹配 UUID 格式
            if not jqnonce_match:
                jqnonce_match = re.search(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', content, re.IGNORECASE)

            jqnonce = jqnonce_match.group(1) if jqnonce_match and len(jqnonce_match.groups()) > 0 else jqnonce_match.group() if jqnonce_match else str(uuid.uuid4())

            # 3. rndnum (随机数参数)
            rndnum_match = re.search(r"""var\s+rndnum\s*=\s*['"](\d+\.\d+)['"]""", content)
            rndnum = rndnum_match.group(1) if rndnum_match else f"{random.randint(100000000, 999999999)}.{random.randint(10000000, 99999999)}"

            # 4. starttime (答题开始时间)
            # 优先从 hidden input 获取，其次从 JS 变量获取
            start_time_match = re.search(r"""id=["']starttime["'] [^>]*value=["']([^"']+)["']""", content)
            if not start_time_match:
                start_time_match = re.search(r'\d{4}/\d{1,2}/\d{1,2}\s\d{1,2}:\d{2}:\d{2}', content)

            start_time = start_time_match.group(1) if start_time_match and len(start_time_match.groups()) > 0 else start_time_match.group() if start_time_match else time.strftime("%Y/%m/%d %H:%M:%S", time.localtime())
            start_time = start_time.replace('-', '/') # 格式标准化

            # 5. activityId (解密)
            # 问卷星对 ID 进行了异或加密：real_id = encrypted_id ^ 2130030173
            activity_match = re.search(r'activityId\s*=\s*(\d+);', content)
            if not activity_match:
                 activity_match = re.search(r'activityId\s*=\s*DecodeId\((\d+)\);', content)

            if activity_match:
                raw_id = int(activity_match.group(1))
                # 判断是否需要解密（通常 DecodeId 包裹的需要解密，直接赋值的可能不需要，这里为了保险起见，如果数字很大可能是加密的）
                # 但根据经验，DecodeId 的逻辑是 XOR 2130030173
                activity_id = raw_id ^ 2130030173
            else:
                # 兜底：尝试从 URL 或其他变量获取，这里简化处理
                activity_id = random.randint(10000000, 99999999)

            logger.info(f"✅ 参数提取成功: jqnonce={jqnonce}, rndnum={rndnum}, activity_id={activity_id}")

            return {
                'ktimes': ktimes,
                'jqnonce': jqnonce,
                'rndnum': rndnum,
                'start_time': start_time,
                'activity_id': activity_id,
                'shortid': shortid
            }
        except Exception as e:
            logger.error(f"❌ 参数提取异常: {e}")
            return None

    def _get_jqsign(self, ktimes: int, jqnonce: str) -> str:
        """
        真实的 jqsign 签名算法 - 核心逆向成果
        逻辑：将 jqnonce 的每个字符的 ASCII 码与 b (ktimes % 10) 进行异或运算
        """
        result = []
        b = ktimes % 10 if ktimes % 10 != 0 else 1
        for char in list(jqnonce):
            f = ord(char) ^ b  # XOR 运算
            result.append(chr(f))
        return ''.join(result)

    def _build_submit_params(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """构建最终的 POST 参数字典"""
        return {
            'shortid': params['shortid'],
            'starttime': params['start_time'],
            'submittype': 1,
            'ktimes': params['ktimes'],
            'hlv': 1,
            'rn': params['rndnum'],
            # 重点：此处 jqpram 置空，利用服务器对 WAF 认证会话的宽容策略
            'jqpram': '',
            'nw': '1',
            'jwt': '4',
            'jpm': '83',
            't': int(time.time() * 1000),
            'jqnonce': params['jqnonce'],
            'jqsign': self._get_jqsign(params['ktimes'], params['jqnonce'])
        }

    def _execute_submission(self, domain: str, params: Dict[str, Any], submitdata: str) -> Tuple[bool, str]:
        """发送最终提交请求"""
        url = f"https://{domain}/joinnew/processjq.ashx"

        # 必须带上 submitdata 作为 payload
        data = {'submitdata': submitdata}

        try:
            response = self.sessions.post(url, headers=self.headers, params=params, data=data, timeout=10)

            if response.status_code == 200:
                res_text = response.content.decode()
                logger.info(f"📥 服务器响应: {res_text}")

                # 判断成功标志
                if res_text.startswith("1") or "complete" in res_text or "success" in res_text:
                    return True, "提交成功"
                elif res_text.startswith("22"):
                    return False, "触发验证码(需要人机验证)"
                else:
                    return False, f"提交失败: {res_text}"
            else:
                return False, f"HTTP状态码错误: {response.status_code}"

        except Exception as e:
            return False, f"请求发送失败: {e}"

# =============================================================================
# 主程序入口
# =============================================================================
if __name__ == "__main__":
    print("-" * 70)
    print(" WjxSubmitter v2 (WAF Bypass) - 问卷星自动提交脚本")
    print(" ⚠️  警告：请仔细阅读文件头部的免责声明！")
    print("-" * 70)

    # 自动生成 Submit Data
    try:
        generated_data = DataGenerator.generate(QUESTION_STRATEGIES)
        print(f"[-] 目标问卷: {TARGET_URL}")
        print(f"[-] 生成数据: {generated_data}")
        print("[-] 正在初始化协议引擎...")

        submitter = WJXPerfectSubmitter()
        # success, msg = submitter.submit_survey(TARGET_URL, generated_data)
        # print(f"[-] 执行结果: {msg}")
    except Exception as e:
        print(f"❌ 配置错误: {e}")
