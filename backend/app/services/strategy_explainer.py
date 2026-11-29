"""把已保存的策略源码翻译成用户能看懂的大白话（只读，不改策略）。

与 AI 生成/迭代分开：这里只输出解释文本，不产生代码、不写文件、不触碰任何缓存。
"""
from __future__ import annotations

from app.services.ai_provider import generate_ai_text

_EXPLAIN_PROMPT = """你是 A 股量化策略解读助手。用户会给你一份策略 Python 源码，请把它翻译成没有编程基础也能看懂的中文大白话。

要求：
1. 只依据源码实际内容；源码没有定义的规则写「源码未定义」，不要脑补。
2. 不要贴代码、不要解释 Python 语法、不要使用内部字段名或英文枚举名。
3. 按下面四段输出，每段一个标题，标题后紧跟 2-4 句短句：
   一、这个策略在挑什么样的股票
   二、挑出来后按什么顺序排名
   三、什么时候买、什么时候卖
   四、参数怎么调、有哪些风险
4. 区分「策略自己的规则」和「回测/交易制度约束」（如 T+1、涨跌停不可成交），不要把制度当成策略规则。
5. 结尾单独一行：AI 解读仅供参考，不构成投资建议。
"""


async def explain_strategy(code: str) -> str:
    """返回策略的大白话解读；AI 未返回正文时按失败处理。"""
    text = await generate_ai_text(
        [
            {"role": "system", "content": _EXPLAIN_PROMPT},
            {"role": "user", "content": f"策略源码：\n```python\n{code}\n```"},
        ],
        temperature=0.2,
        max_tokens=1200,
        timeout=60,
    )
    explanation = text.strip()
    if not explanation:
        raise RuntimeError("AI 未返回解读内容")
    return explanation
