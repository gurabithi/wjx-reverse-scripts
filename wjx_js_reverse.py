"""
====================================================================================
【免责声明 / DISCLAIMER】

本脚本（以下简称"软件"）仅供计算机科学、网络安全及逆向工程领域的学术研究和教学演示之用。
This software is strictly for educational and research purposes in computer science and network security.

1. 合法性：用户在使用本软件时，必须严格遵守当地法律法规。
2. 无害性：请勿将本软件用于任何破坏目标系统正常运行、恶意刷票、DDoS 攻击或非法牟利的行为。
3. 免责：开发者不对任何人因使用本软件而产生的任何直接或间接后果负责。
4. 归属：本软件涉及的目标网站接口及其知识产权归原公司所有。

如果您的目标是合规开展样本收集，而不是进行协议研究，
可以自行了解 [问卷鸭](https://wjxya.cn) 这类 Human-in-the-Loop 方案作为相关方向参考。
====================================================================================
"""

import requests
import logging
import random
import time
import re
import math
import datetime
from typing import List, Dict, Optional, Tuple, Union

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

class WjxSubmitter:
    """问卷星提交器 - 算法逆向版 (JS Reverse Edition)"""

    def __init__(self):
        self.session = requests.Session()
        self.short_id = ""
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36",
        }

    def submit_survey(self, survey_url: str, submitdata: str) -> Tuple[bool, str]:
        """提交问卷的主入口"""
        try:
            # 提取shortId
            match = re.search(r'/vm/([a-zA-Z0-9]+)', survey_url)
            if not match:
                return False, "无法提取问卷ID"

            self.short_id = match.group(1)
            logger.info(f"🆔 问卷ID: {self.short_id}")

            # 执行提交
            return self._submit(submitdata)

        except Exception as e:
            logger.error(f"❌ 提交异常: {e}")
            return False, f"提交异常: {str(e)}"

    def _submit(self, submitdata: str) -> Tuple[bool, str]:
        """执行完整的提交流程"""
        try:
            # 步骤1: 建立会话获取cookies
            content = self._get_cookies()
            if not content:
                return False, "获取cookies失败"

            # 步骤2: 从页面提取参数
            activity_id, params = self._get_params(content)
            if not params:
                return False, "提取页面参数失败"

            # 步骤3: 清理headers准备提交
            if 'X-Forwarded-For' in self.headers:
                self.headers.pop('X-Forwarded-For')

            # 步骤4: 执行提交请求序列
            return self._execute_submit_sequence(activity_id, params, submitdata)

        except Exception as e:
            logger.error(f"❌ 提交流程失败: {e}")
            return False, f"提交流程失败: {str(e)}"

    def _get_cookies(self) -> Optional[str]:
        """建立会话并获取必要的cookies"""
        try:
            # 设置随机IP头，模拟不同来源
            self.headers['X-Forwarded-For'] = f'{112}.{random.randint(64, 68)}.{random.randint(0, 255)}.{random.randint(0, 255)}'

            # 访问问卷页面
            response = self.session.get(f'https://www.wjx.cn/vm/{self.short_id}.aspx',
                                      headers=self.headers, timeout=10)
            if response.status_code != 200:
                return None

            # 访问jQuery插件 (模拟真实浏览器行为)
            self.session.get("https://image.wjx.cn/js/plugin/jquery-viewer.js?v=3219",
                           headers=self.headers, timeout=10)

            # 访问wu.json (获取基础token)
            res2 = self.session.get('https://ynuf.aliapp.org/w/wu.json',
                                  headers=self.headers, timeout=10)

            # 设置特定cookies (这些是逆向分析得到的固定值或模式，用于绕过基础风控)
            self.session.cookies.update({
                'ssxmod_itna': 'Qq0xyWK7qYqq2Dl4iwlEYGCIG8KN6Eo43D7W+zDBMhd4iNDnD8x7YDv+I5dw73O0Enxa45mRw4aeWQrcAxfi0hphaN3g+reDHxY=DU=7doDx1q0rD74irDDxD3Db4QDSDWKD9D0+kSBuqtDm4GWCqGfDDoDYR=nDitD4qDB+2dDKqGgCLhbCkrXzlUdLkGPsBxyD0UQxBdt8cuo1P9bSkrTrpiaiqGySPGuRMtVDMbDCoUVnwisC+ho+A5KYo3YQDAQYGGhi+qN/0DKt44f5GwKW0PoSE1DG4d9TrD==',
                'ssxmod_itna2': 'Qq0xyWK7qYqq2Dl4iwlEYGCIG8KN6Eo43D7WD8q10AnDGNI3Gaz70IoBQGx8gOFNKcWlSyjbulxQgbm3=4lBpANsWRB0Eqf9laRw/n4miHA5vRgkiG0DT9COn6LzWUWSuNNtHZhNWTAGKRoMfqtnYl0/eQjcelt9GS=KOSQlfWbyme05vAeGjEQ31BrG3BrKD1KKB+Rto=qTvEwOk19=TkF75jN0WptE/T6HoFuH0CnvWz3404u8T47F=iOG3=EmSCf8QtWXMz6EsBxHs8uxIhpfI/9jXmcbK4+5FdWv6H1jzyoSnIaup5dO68QhcA6QWeEEtqDtz1fZZej238E08n=77ExljpZ+nE=cQhv0pnxeq/2/0huZ4qC2QKf/DY3IrrImRlGQQu7lXRDhaRDa8u7nbhU2a8n++bqG4DQKFD08DijbYD=='
            })

            # 生成token请求 (模拟阿里系防护验证)
            rand_chars = 'GwWKhOu41p50+P3j7ad9FmtEMZ/8oVHYJicCg6fbLqAkyBxQX=Rl2erUvDInzTSsN'
            random_string = ''.join(random.choice(rand_chars) for _ in range(570))

            token_data = {
                'data': f"107!{random_string}==",
                'xa': "FFFF00000000016770EE",
                'xt': "",
                'efy': 1
            }

            self.session.post('https://ynuf.aliapp.org/service/um.json',
                                   headers=self.headers, data=token_data, timeout=10)

            return response.content.decode()

        except Exception as e:
            logger.error(f"❌ 获取cookies失败: {e}")
            return None

    def _get_params(self, content: str) -> Tuple[Optional[int], Optional[Dict]]:
        """从页面内容提取提交参数 (核心逆向逻辑)"""
        try:
            # 提取ktimes (模拟鼠标移动次数，随机化增加真实感)
            ktimes = random.randint(57, 143) + int(random.random() * 286)

            # 提取jqnonce (加密混淆参数1)
            jqnonce = None
            jqnonce_match = re.search(r"""var\s+jqnonce\s*=\s*['"]([0-9a-f-]{36})['"]""", content)
            if jqnonce_match:
                jqnonce = jqnonce_match.group(1)
            else:
                uuid_match = re.search(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', content)
                if uuid_match:
                    jqnonce = uuid_match.group()

            if jqnonce is None:
                return None, None

            # 提取rndnum (加密混淆参数2)
            rndnum = None
            rndnum_match = re.search(r"""var\s+rndnum\s*=\s*['"](\d+\.\d+)['"]""", content)
            if rndnum_match:
                rndnum = rndnum_match.group(1)
            else:
                num_match = re.search(r'(\d{9,10}\.\d{8})', content)
                if num_match:
                    rndnum = num_match.group(1)

            if rndnum is None:
                return None, None

            # 提取starttime (开始答题时间)
            start_time = None
            starttime_match = re.search(r"""<input[^>]*id=['"]starttime['"][^>]*value=['"]([^'"]+)['"]""", content)
            if starttime_match:
                start_time = starttime_match.group(1).replace('-', '/')
            else:
                js_time_match = re.search(r'(\d{4}[/-]\d{1,2}[/-]\d{1,2}\s\d{1,2}:\d{2}:\d{2})', content)
                if js_time_match:
                    start_time = js_time_match.group(1).replace('-', '/')

            if start_time is None:
                return None, None

            # 提取activityId (问卷真实ID)
            activity_id = None
            decode_match = re.search(r'activityId\s*=\s*DecodeId\s*\(\s*(\d+)', content)
            if decode_match:
                raw_activity_id = int(decode_match.group(1))
                activity_id = raw_activity_id ^ 2130030173
            else:
                patterns = [r'var\s+activityId\s*=\s*(\d+)', r'activityId\s*=\s*(\d+)', r"""activity[_\s]*id['"]?\s*[=:]\s*(\d+)"""]
                for pattern in patterns:
                    match = re.search(pattern, content, re.IGNORECASE)
                    if match:
                        raw_activity_id = int(match.group(1))
                        activity_id = raw_activity_id ^ 2130030173
                        break

            if activity_id is None:
                activity_id = 123456789

            # 计算核心加密参数 (JS逆向)
            jqsign = self._get_jqsign(ktimes, jqnonce)
            jqpram = self._get_jqpram(rndnum, str(activity_id), start_time)

            params = {
                'shortid': self.short_id,
                'starttime': start_time,
                'submittype': 1,
                'ktimes': ktimes,
                'hlv': 1,
                'rn': rndnum,
                'jqpram': jqpram,
                'nw': '1',
                'jwt': '4',
                'jpm': '83',
                't': int(time.time() * 1000),
                'jqnonce': jqnonce,
                'jqsign': jqsign,
            }

            return activity_id, params

        except Exception as e:
            logger.error(f"❌ 参数提取失败: {e}")
            return None, None

    def _get_jqsign(self, ktimes: int, jqnonce: str) -> str:
        """计算jqsign: 简单的XOR加密"""
        try:
            result = []
            b = ktimes % 10 if ktimes % 10 != 0 else 1
            for char in jqnonce:
                f = ord(char) ^ b
                result.append(chr(f))
            return ''.join(result)
        except Exception:
            return jqnonce

    def _get_jqpram(self, rndnum: str, activity_id: str, start_time: str) -> str:
        """计算jqpram: 复杂的混淆加密算法"""
        try:
            def abcd1(num):
                return self._abcd2(num, 3597397)

            def abcd3(num, charset):
                if num - 62 < 0:
                    return charset[num:num+1]
                remainder = num % 62
                quotient = int(num / 62)
                return abcd3(quotient, charset) + charset[remainder:remainder+1]

            def abcd4(indices, text):
                chars = list(text)
                length = len(text)
                for digit_str in indices:
                    digit = int(digit_str)
                    if digit < length:
                        temp = chars[digit]
                        chars[digit] = chars[length - 1 - digit]
                        chars[length - 1 - digit] = temp
                return ''.join(chars)

            def abcd5(text):
                char_sum = sum(ord(c) for c in text)
                length = len(text)
                offset = char_sum % length
                return text[offset:] + text[:offset]

            rn_prefix = int(rndnum.split('.')[0])
            processed_rn = abcd1(rn_prefix)

            dt = datetime.datetime.strptime(start_time.replace('-', '/'), '%Y/%m/%d %H:%M:%S')
            timestamp = int(dt.timestamp())

            timestamp_str = str(timestamp)
            if timestamp % 10 > 0:
                timestamp_str = timestamp_str[::-1]

            combined_num = int(timestamp_str + "89123")
            combined_str = str(combined_num) + str(processed_rn)
            indices = list(combined_str)

            charset = "kgESOLJUbB2fCteoQdYmXvF8j9IZs3K0i6w75VcDnG14WAyaxNqPuRlpTHMrhz"
            processed_charset = abcd4(indices, charset)

            final_num = combined_num + processed_rn + int(activity_id)
            jq_param = abcd3(final_num, processed_charset)

            return abcd5(jq_param)

        except Exception as e:
            logger.error(f"❌ jqpram计算失败: {e}")
            return "default_jqpram"

    def _abcd2(self, x: int, y: int) -> int:
        """处理32位整数溢出的位运算"""
        SPLIT_MASK = 2147483648
        MAX_VAL = 2147483647
        x_high = int(x / SPLIT_MASK)
        y_high = int(y / SPLIT_MASK)
        x_low = int(x) & MAX_VAL
        y_low = int(y) & MAX_VAL
        high_result = x_high ^ y_high
        low_result = x_low ^ y_low
        return high_result * SPLIT_MASK + low_result

    def _execute_submit_sequence(self, activity_id: int, params: Dict, submitdata: str) -> Tuple[bool, str]:
        """执行提交请求序列 (模拟浏览器完整请求链)"""
        try:
            if 'X-Forwarded-For' in self.headers:
                del self.headers['X-Forwarded-For']

            self.headers.update({
                'Origin': 'https://www.wjx.cn',
                'Host': 'www.wjx.cn',
                'X-Requested-With': 'XMLHttpRequest',
                'Referer': f'https://www.wjx.cn/vm/{self.short_id}.aspx'
            })

            # 1. 访问等待图片 (行为模拟)
            try:
                self.session.get('https://image.wjx.cn/images/wjxMobile/wait.gif',
                               headers=self.headers, timeout=5)
            except: pass

            # 2. 发送预日志 (行为模拟)
            try:
                playload = {"APIVersion": "0.6.0", "a": activity_id, 'pd': submitdata}
                self.session.get("https://sojump.cn-hangzhou.log.aliyuncs.com/logstores/activitypostdata/track.gif",
                                params=playload, headers=self.headers, timeout=5)
            except: pass

            # 3. 主提交
            url = "https://www.wjx.cn/joinnew/processjq.ashx"
            data = {'submitdata': submitdata}
            response = self.session.post(url, headers=self.headers, params=params, data=data, timeout=10)

            if response.status_code == 200:
                result = response.content.decode()
                logger.info(f"📤 提交响应: {result}")

                # 4. 后续日志 (行为模拟)
                try:
                    log_params = {"APIVersion": "0.6.0", "a": activity_id, 'pd': result}
                    self.session.get('https://sojump.cn-hangzhou.log.aliyuncs.com/logstores/activitypostdata/track.gif',
                                   headers=self.headers, timeout=5, params=log_params)
                    finish_url = f'https://sojump.cn-hangzhou.log.aliyuncs.com/logstores/activityfinish/track.gif?APIVersion=0.6.0&activity={activity_id}&source=1&weixin=0&vip=0&qtype=1&qw=0'
                    self.session.get(finish_url, headers=self.headers, timeout=5)
                except: pass

                if result == "1" or "complete" in result.lower() or "success" in result.lower():
                    return True, "提交成功"
                else:
                    return False, f"提交失败(响应内容: {result})"
            else:
                return False, f"HTTP错误: {response.status_code}"

        except Exception as e:
            return False, f"提交序列失败: {str(e)}"

# =============================================================================
# 主程序入口
# =============================================================================
if __name__ == "__main__":
    print("-" * 70)
    print(" WjxSubmitter v1 (Algorithm Reverse) - 问卷星自动提交脚本")
    print(" ⚠️  警告：请仔细阅读文件头部的免责声明！")
    print("-" * 70)

    # 自动生成 Submit Data
    try:
        generated_data = DataGenerator.generate(QUESTION_STRATEGIES)
        print(f"[-] 目标问卷: {TARGET_URL}")
        print(f"[-] 生成数据: {generated_data}")
        print("[-] 正在初始化算法引擎...")

        submitter = WjxSubmitter()
        # success, msg = submitter.submit_survey(TARGET_URL, generated_data)
        # print(f"[-] 执行结果: {msg}")
    except Exception as e:
        print(f"❌ 配置错误: {e}")
