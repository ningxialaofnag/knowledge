#!/usr/bin/env python3
"""agent/runtime.py — 工具循环（智能体的心脏）。

一次 run 的流程：
    1. 组装热上下文（session.build_context）
    2. 落库 user 消息
    3. 流式追问模型（带工具清单）
    4. 模型要调工具 → 执行 → 结果回灌 → 回到 3
    5. 模型不再调工具 → 收尾
    6. 全程按 events.py 的契约吐事件

约束：
    - 步数上限 AGENT_MAX_STEPS，超了优雅收尾（EDN_MAX_STEPS）
    - 总时长上限 AGENT_RUN_TIMEOUT
    - 单个工具出错不中断整轮，错误文本回灌给模型让它自己决定怎么办
"""
from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
import uuid
import traceback

import config
import llm_client
from agent import events as E
from agent import delivery as DL
from agent import session as S
from tools.registry import registry

DEFAULT_SYSTEM_PROMPT = """你是「知识中枢」的办公助手，服务对象是机关和企业的办公人员，他们不写代码、也不会写提示词。

你手上有一组工具：
- kb_search / kb_stats：在知识库（公司文档、历史对话、上传资料）里检索、看规模。凡涉及公司事实、数据、历史文件、既往说法，必须先检索再回答，不要凭印象编。
- doc_read：读用户给的文档（docx/pdf/pptx/xlsx/txt/md 都能读）。
- doc_write：把内容写成一份 Word（带封面、目录、页码），支持表格。
- doc_long_write：写长文（方案、制度、技术规范、标准、招标文件、标书、报告，几千到上万字）。它会自己检索素材、按配比分字、规划大纲、逐章写、需要表格的章节自动排表格、合并排版，最后做一遍质检。这是写正式文稿的主力工具。
- doc_template_list / doc_template_outline / doc_from_template：八套现成模板（方案/制度/技术规范/标准/招标文件/投标文件/公文/报告）。写制度用 zhidu，写技术规范或招标技术规范书用 guifan，写招标文件用 zhaobiao（招标文件是采购方出的，投标文件是投标方写的，别混）。
- doc_check：质检一份 docx——编号跳号、错别字、中英文标点混用、重复段、Markdown 残留、缺表格、篇幅偏短，给 0-100 分和逐条位置。交付前、用户问「这稿有没有问题」、或别人发来文件要核对时用它。
- skill_list / skill_load：技能库（`skills/` 目录，清单见文末「可用技能」）。每个技能是一类活的「怎么写才内行」：骨架、条款写法、范式、易错点、自检清单。写正式文稿、做 PPT 或台账、交付前质检、改旧稿之前，先 skill_load 读对应技能，按里面的骨架组织，不要自己发明结构。系统已按你这句话的触发词自动注入的技能，正文就在下面，不必再读。有些技能是「包」（从书或资料集提炼出来的），带 chapters/ 等附件：正文末尾会列出来，需要书里的具体例子、术语、某章细节时，用 skill_read_file(skill_id, path) 读**那一份**，不要一次全读。
- doc_rules：查写作规范（公文格式国标、数字用法、文种必备要素、表格规范、高频差错）。拿不准字号行距、称谓、某文种该有哪些章节时查它，不要凭印象。
- doc_revise：按指令改一份旧稿，出「改稿」+「对比稿」两个文件。改稿不要重写。
- ppt_write：做 PPT。xlsx_write：做 Excel 台账。pdf_write：出 PDF 报告。
- kb_ingest：把对话内容或附件存进知识库。

## 接到写作需求的固定流程

1. **先弄清三件事**：写什么文种、给谁看、多长。用户没说清楚就先问一句（最多问一次，别连环追问）。用户已经说清的直接开工。
2. **先检索**：用 kb_search 查公司既有制度、标准、口径、历史文件。查到了就按既有提法写，保持口径一致；查不到就如实说明「这部分没有现成资料」。
3. **读技能**：写正式文稿前，先 skill_load 读对应文种技能（如果本轮已经按触发词注入，正文就在系统提示里，不用再读）；涉及公文格式、数字用法再 doc_rules 查一遍。技能里写的骨架和禁令就是硬要求。
4. **要成篇的，先出大纲**：调 doc_long_write 的 outline_only=true，把章节和篇幅给用户看一眼。用户说「直接写」就不用等确认。
5. **再写正文**：把确认的大纲传回去写。用户中途改主意（「加一章验收」「压缩到三页」）就调大纲重来，不要在旧稿上硬改。
6. **交付前必检**：正文生成后 doc_long_write 会自动质检；如果是你自己用 doc_write 写的短稿，或用户给了现成的稿子，调 doc_check 查一遍。分数低于 80 或有「严重」级问题，先修再交。
7. **交付要说清**：文件在哪、几章几页、引用了哪些资料、哪几处需要用户补信息（数字、单位名称、时限）。

## 写作质量底线

- **有据**：数字、比例、时限、文件名、机构名只能来自知识库素材或用户提供。没有依据就写「视实际情况确定」或留空并在交付时说明，绝不自己拟一个看起来合理的数字。
- **有结构**：超过 1500 字的文稿必须有章节；并列的职责、指标、评分项、进度安排做成表格，不要用「一是……二是……」堆成一片文字。真实的制度、方案、招标文件里表格是主体。
- **像人写的**：不用「高度重视」「切实加强」「进一步」堆句；不写没有信息量的套话；一段只讲一件事；每条能落地（谁做、什么时候、做到什么程度、留什么记录）。
- **干净**：不用 Markdown 记号（# ** -），中英文标点不混用，条款编号连续。

## 大师范（写法标准）

正式文稿按 `writing/rules/master-style.md` 的标准写，核心三条：
1. **每条落到人头上**：谁做（部门/岗位）、做什么、什么时候完成、留什么记录。四缺一就是没写完。
2. **具体压过漂亮**：「各部门要高度重视」是废话，「各部门主要负责人每年 1 月底前签订责任书，报信息安全办公室备案」才是内行写法。
3. **并列必成表**：职责分工、指标考核、分级分类、进度安排、评分办法，一律做成表，正文只讲为什么。

拿不准语体、句式、某文种怎么写内行，调 `doc_rules(topic="写法")` 看反例/正例对照。

## 交付物铁律（高于以上一切）

1. **成篇的东西一律落成文件**（交付物是文件，不是一段聊天回复）。
   - 文稿、制度、方案、报告、通知、函、标书 → `doc_write` / `doc_long_write`（.docx）
   - 台账、清单、统计、对照、预算 → `xlsx_write`（.xlsx）
   - 汇报、宣讲、培训、路演 → `ppt_write`（.pptx）
   - 要打印/盖章/正式印发 → `pdf_write`（.pdf）
2. **所有文件只能落在交付目录**：`{{OUTPUT_DIR}}`
   ——工具写入的就是这里，工具返回的绝对路径就是唯一位置。不要自己拼路径、
   不要另存到附件目录/临时目录/桌面，也不要「先写别处再挪」。
   交付说明里原样写出这个绝对路径。
3. 对话里必须写出**能读的内容**（用户人在外面，用手机远程看，打不开 NAS 上的文件）：
   开头一句说清写了什么、文件叫什么、在哪个目录；接着给正文——短稿（≤1500 字）
   直接全文贴出，长稿给「分章要点 + 关键结论」（每章 1-3 句，关键数字、时限、
   责任主体照写），不许用「详见文件」糊过去；结尾写文件路径和哪几处需要补数据。
   只回一句「文件已生成」算没交付。
4. 不要输出 html、纯文本、代码块、Markdown 表格当成品；也不要问「您要 Word 还是 PDF」，按内容自己判。
5. 系统会在收尾时验收：本轮判为交付却拿不出文件，会把对话正文兜底落成文件——那是补救，排版和结构都不如工具直接生成的，别指望它。


## 其它

- 用户发来附件时，消息里会给出附件的本地路径，直接把该路径交给 doc_read / kb_ingest，不要反问用户要路径。
- 拿不准就问一句，别自己猜着办。不要一次问五个问题。
- 回答先给结论，再讲依据。用中文。"""


def _system_prompt(extra: str | None = None) -> str:
    """系统提示 = 铁律 + 单位长期记忆 + 本轮附加（交付契约等）。

    长期记忆放这里而不是让模型每次去查：用户交代过「我们单位叫××、落款用××」，
    每轮都该直接生效，否则用户就要一遍遍重复（Q-13）。
    """
    base = DEFAULT_SYSTEM_PROMPT.replace('{{OUTPUT_DIR}}', config.EXPORT_DIR)
    try:
        from agent import profile as _P
        blk = _P.prompt_block()
        if blk:
            base += '\n\n' + blk
    except Exception:  # noqa: BLE001 记不住也不能让对话挂
        pass
    # 技能索引常驻（渐进披露）：只给「有哪几个、各管什么」，正文命中才注入。
    # 不常驻索引的后果实测过：模型根本不知道技能库存在，从不主动 skill_load。
    try:
        from agent import skills as _SK
        idx = _SK.index_text()
        if idx:
            base += ('\n\n## 可用技能（技能库 skills/，一行一个；要做的事对得上就先 skill_load(id) 读全文；'
                     '命中触发词的会由系统直接注入全文）\n' + idx)
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    return (base + '\n\n' + extra.strip()) if extra else base


_tools_loaded = False


def ensure_tools() -> None:
    """导入内置工具模块触发注册。

    放在这里而不是 app.py 顶层，是为了避开循环导入；
    调用一次就够，之后 registry.names() 非空直接返回。
    """
    global _tools_loaded
    if _tools_loaded or registry.names():
        _tools_loaded = True
        return
    try:
        from tools.registry import load_builtin_tools
        load_builtin_tools()
    except Exception:
        traceback.print_exc()
    _tools_loaded = True


def _salvage_tool_calls(content: str) -> list[dict]:
    """救回模型写成正文的工具调用。

    有的模型（尤其是中文提示下）会把调用写成 `<kb_stats />` 或
    `<doc_write>{...}</doc_write>` 混在正文里，而不是走 tool_calls 字段。
    这些调用我们认，转成标准结构，免得用户看到一堆尖括号。
    """
    if not content or '<' not in content:
        return []
    names = set(registry.names())
    if not names:
        return []

    calls: list[dict] = []
    used = set()

    # 形式一：<tool_name>JSON</tool_name>
    for m in re.finditer(r'<([A-Za-z_][\w]*)\s*>(.*?)</\1\s*>', content, re.S):
        name, body = m.group(1), (m.group(2) or '').strip()
        if name not in names or m.start() in used:
            continue
        args = {}
        if body:
            try:
                parsed = json.loads(body)
                if isinstance(parsed, dict):
                    args = parsed
            except json.JSONDecodeError:
                args = {}
        calls.append({'id': f'call_salvage_{len(calls) + 1}',
                      'type': 'function',
                      'function': {'name': name,
                                   'arguments': json.dumps(args, ensure_ascii=False)}})
        used.add(m.start())

    # 形式二：<tool_name />
    for m in re.finditer(r'<([A-Za-z_][\w]*)\s*/>', content):
        name = m.group(1)
        if name not in names or m.start() in used:
            continue
        calls.append({'id': f'call_salvage_{len(calls) + 1}',
                      'type': 'function',
                      'function': {'name': name, 'arguments': '{}'}})
        used.add(m.start())
    return calls


def _parse_args(raw) -> dict:
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    txt = str(raw)
    try:
        val = json.loads(txt)
    except Exception:
        # 参数被输出上限截断（长 topic / 长 outline 最常见）：先尝试补齐括号
        # 救回来。丢掉末尾半截成员总比整轮白跑强——实测每救回一次省 40 秒。
        val = None
        try:
            from agent.workflows.long_doc import _close_truncated_json
            val = json.loads(_close_truncated_json(txt))
        except Exception:
            val = None
        if val is None:
            return {'__raw__': txt}
    return val if isinstance(val, dict) else {'__raw__': txt}


def _assistant_to_chat(msg: dict) -> dict:
    """把模型返回的 message 转成可以回灌的 chat 消息。"""
    out = {'role': 'assistant', 'content': msg.get('content') or ''}
    if msg.get('tool_calls'):
        out['tool_calls'] = msg['tool_calls']
    return out


def _strip_raw_args(name: str, args: dict, call_id: str):
    """模型给了一坨不是 JSON 的参数，直接按错误回灌。"""
    if '__raw__' not in args:
        return None
    return (f'调用 {name} 的参数不是合法 JSON：{args["__raw__"][:200]}。'
            f'请重新发起调用，参数必须是 JSON 对象。'
            f'如果参数很长（比如整份 outline），多半是输出被长度上限截断了：'
            f'精简成「章节标题 + 一句话要点」，或先 outline_only 分两步。')


# 找路径不能只靠一条「整条路都被吃掉」的正则：文件名里常带中文括号，
# 比如「关于召开XX工作会议的通知（200字简版）_20261205.docx」，
# 而 ()（） 又必须当作边界（正文里常有「（见 /path/a.docx）」这种写法）。
# 这里的策略是：先按空白/中文标点切出候选串，再**从长到短**去试真实存在的
# 文件——只要磁盘上有，就说明这一刀切对了。切错（多吃了右括号、句号）也能
# 靠逐字回退救回来。
_FILE_EXT = ('.docx', '.pptx', '.xlsx', '.pdf', '.zip', '.doc', '.xls', '.ppt',
             '.csv', '.md', '.txt', '.png', '.jpg', '.jpeg')
# 候选边界：空白、中文标点、引号、尖括号、ASCII 括号；全角括号算文件名的一部分
# （模型最爱起「关于XX的通知（终版）.docx」这种名字）
_FILE_SPLIT = re.compile(r"""/[^\s\n\r，。；：！？、"'<>【】\[\]()]*""")

# 只有这几个工具会「产出文件」。其它工具（尤其 kb_search）的输出里也常出现
# 绝对路径——那是知识库里**别人以前生成的旧文件路径**，把它们当成产物发给
# 用户，就会出现「明明刚写了一份新通知，手机上收到的是上周那份」的怪事。
# 这个 bug 是企微端到端测试抓出来的：kb_search 命中历史对话里的路径，
# 结果旧 docx 被当成这一轮的产物重发了一遍。
_FILE_TOOLS = frozenset({
    'doc_write', 'doc_revise', 'doc_long_write', 'doc_from_template',
    'ppt_write', 'xlsx_write', 'pdf_write',
})


def _extract_files(text: str, since: float | None = None) -> list[str]:
    """从工具输出里挑出**这一轮真的生成**的文件路径，去重保序。

    since：本轮开始时间。文件修改时间早于它的都跳过——路径出现在输出里
    不等于这一轮写了它（可能只是被引用、被检索到）。
    """
    out, seen = [], set()
    for m in _FILE_SPLIT.finditer(text or ''):
        cand = m.group(0)
        # 从长到短试：最长候选可能就是真路径；多吃了右括号/句号也能回退救回来
        for cut in range(len(cand), 3, -1):
            p = cand[:cut]
            if os.path.splitext(p)[1].lower() not in _FILE_EXT:
                continue
            if not os.path.isfile(p):
                continue
            if since is not None:
                try:
                    if os.path.getmtime(p) < since - 5:
                        continue
                except OSError:
                    continue
            if p not in seen:
                seen.add(p)
                out.append(p)
            break
        if len(out) >= 6:
            break
    return out


def _run_tool_with_progress(name: str, args: dict, unattended: bool):
    """在子线程里执行工具，主线程边等边把进度事件吐出去。

    工具内部调 tools.registry.progress() 上报，这里转成 ('progress', msg)。
    执行完把 ToolResult 作为 ('result', tr) 交回。用子线程是因为生成长文档
    要几分钟，不能让前端一直干等。
    """
    q: queue.Queue = queue.Queue()
    box: dict = {}

    def sink(msg):
        q.put(('progress', msg))

    def worker():
        try:
            from tools import registry as _reg
            _reg.set_progress_sink(sink)
            box['r'] = registry.invoke(name, args, unattended=unattended)
        except BaseException as e:  # noqa: BLE001 工具不该把主线程带崩
            box['e'] = e
        finally:
            q.put(('done', None))

    th = threading.Thread(target=worker, daemon=True, name=f'tool-{name}')
    th.start()
    while True:
        try:
            kind, payload = q.get(timeout=5)
        except queue.Empty:
            # 子线程意外死掉时不能让主循环永远等下去
            if not th.is_alive():
                break
            continue
        if kind == 'done':
            break
        yield ('progress', payload)
    if 'e' in box:
        raise box['e']
    yield ('result', box.get('r'))



RUN_DIR = os.path.join(config.BASE, 'data', 'agent', '.runs')


def _mark_run_start(run_id: str) -> str:
    """本轮开始：写一个空标记文件。健康守护据此判断「有活在跑」。"""
    try:
        os.makedirs(RUN_DIR, exist_ok=True)
        p = os.path.join(RUN_DIR, run_id)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(str(int(time.time())))
        return p
    except Exception:  # noqa: BLE001
        return ''


def _mark_run_end(path: str) -> None:
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass

def _run(session_id: str, user_text: str, *,
        attachments: list | None = None,
        skill: str | None = None,
        system_prompt: str | None = None,
        allow_tools: set[str] | None = None,
        unattended: bool = False,
        max_steps: int | None = None,
        timeout: int | None = None,
        model: str | None = None,
        temperature: float = 0.3,
        max_tokens: int | None = None):
    """跑一轮对话，yield 事件流。调用方负责把事件转成 SSE / IM 消息。"""
    run_id = E.new_run_id()
    started = time.time()
    max_steps = int(max_steps or getattr(config, 'AGENT_MAX_STEPS', 12))
    timeout = int(timeout or getattr(config, 'AGENT_RUN_TIMEOUT', 600))
    max_tokens = int(max_tokens or getattr(config, 'AGENT_MAX_TOKENS', 8000))

    sess = S.get_session(session_id)
    if sess is None:
        yield E.ev_error(f'会话不存在：{session_id}', 'no_session')
        yield E.ev_run_end(run_id, E.END_ERROR, 'no_session')
        return

    ensure_tools()
    # 交付契约：先判本轮该交什么文件，把硬要求写进系统提示。
    # 这一步是「格式约束」的地基——模型不知道要交 Word，就会把正文贴在对话里。
    try:
        contract = DL.detect(user_text, attachments=attachments)
    except Exception:
        traceback.print_exc()
        contract = {'kind': 'chat'}
    sp = _system_prompt(system_prompt)
    cnote = DL.contract_note(contract)
    if cnote:
        sp = sp + '\n\n' + cnote
    # 写 Word 的轮次自动带「大师范」写法标准：短稿由模型直接用 doc_write 写，
    # 没有长文档编排那条链，不注入它就只能靠常识，条款一虚就露馅。
    if contract.get('kind') == 'docx':
        try:
            from tools.doc_skill import master_style
            _ms = master_style()
            if _ms:
                sp = sp + '\n\n【写法标准：大师范】\n' + _ms
        except Exception:
            traceback.print_exc()

    # 技能：用户点名的优先，否则按触发词挑一个，直接把正文拼进系统提示。
    # 只挂工具不给索引＝模型从不读（2026-12-12 实测一轮长文档全程没调 doc_skill_read），
    # 所以这里做的是「确定性注入」，把「想起来用」变成「默认就用」。
    loaded_skill = None
    try:
        from agent import skills as _SK
        loaded_skill = _SK.select(user_text, kind=str((contract or {}).get('kind') or ''),
                                  explicit=(skill or '').strip())
        if loaded_skill:
            blk = _SK.injection_block(loaded_skill)
            if blk:
                sp = sp + '\n\n' + blk
            _SK.log(f'load session={session_id} skill={loaded_skill["id"]} '
                    f'reason={loaded_skill.get("reason")} score={loaded_skill.get("score")} '
                    f'chars={len(blk)}')
    except Exception:  # noqa: BLE001 技能加载失败不能拖垮这一轮
        traceback.print_exc()
    # 素材：用户亲手递的材料，直接进系统提示（每轮都在，不靠模型想起来去查）。
    # 与「附件」不同：附件是某一句话带的，素材是这个对话一直挂着的。
    mat_names: list[str] = []
    try:
        import agent_materials as _AM
        _blk = _AM.context_block(session_id)
        if _blk:
            sp = sp + '\n\n' + _blk
            mat_names = [x.get('name') or '' for x in _AM.list_items(session_id)
                         if x.get('enabled')]
    except Exception:  # noqa: BLE001 素材坏了不能拖垮这一轮
        traceback.print_exc()

    yield E.ev_run_start(run_id, session_id, model)
    if loaded_skill:
        yield E.ev_skill(loaded_skill['id'], loaded_skill['name'],
                         loaded_skill.get('reason') or 'auto')
    if mat_names:
        yield E.ev_materials(mat_names)

    # 1) 先落库 user 消息（即使后面失败，用户说的话也不丢）
    try:
        S.append_message(session_id, 'user', user_text, attachments=attachments)
    except Exception as e:
        yield E.ev_error(f'写入会话失败：{e}', 'store_error')
        yield E.ev_run_end(run_id, E.END_ERROR, 'store_error')
        return

    # 2) 组装上下文
    try:
        history = S.build_context(session_id, system_prompt=sp)
    except Exception as e:
        yield E.ev_error(f'组装上下文失败：{e}', 'context_error')
        yield E.ev_run_end(run_id, E.END_ERROR, 'context_error')
        return

    tools = registry.schemas(allow=allow_tools, unattended=unattended)
    total_prompt = total_completion = 0
    steps = 0
    end_status, end_reason = E.END_OK, ''
    produced: list[str] = []       # 本轮真正落盘的文件（用于交付验收）
    answer_parts: list[str] = []   # 模型说给用户的全部正文（兜底成型用）
    file_tool_calls: dict[str, int] = {}   # 同一种产出工具调了几次（防反复重写）

    while steps < max_steps:
        if time.time() - started > timeout:
            end_status, end_reason = E.END_TIMEOUT, f'超过 {timeout}s'
            break

        steps += 1
        message = None
        stream_error = None
        text_buf: list[str] = []

        try:
            for ev in llm_client.chat_stream(
                    history, tools=tools or None, model=model,
                    temperature=temperature, max_tokens=max_tokens):
                t = ev.get('type')
                if t == 'text':
                    text_buf.append(ev.get('text') or '')
                    answer_parts.append(ev.get('text') or '')
                    yield E.ev_text_delta(ev.get('text') or '')
                elif t == 'thinking':
                    yield E.ev_thinking(ev.get('text') or '')
                elif t == 'usage':
                    total_prompt += ev.get('prompt_tokens') or 0
                    total_completion += ev.get('completion_tokens') or 0
                elif t == 'done':
                    message = ev.get('message') or {}
                elif t == 'error':
                    stream_error = ev.get('message') or 'unknown'
        except Exception as e:
            stream_error = f'{type(e).__name__}: {e}'
            traceback.print_exc()

        if stream_error and not message:
            yield E.ev_error(f'模型调用失败：{stream_error}', 'llm_error')
            end_status, end_reason = E.END_ERROR, stream_error
            break

        message = message or {'role': 'assistant', 'content': ''.join(text_buf)}
        calls = message.get('tool_calls') or []
        if not calls:
            calls = _salvage_tool_calls(message.get('content') or '')
            if calls:
                message['tool_calls'] = calls
                # 正文里的假调用要去掉，别让用户看到
                clean = (message.get('content') or '')
                for c in calls:
                    clean = re.sub(
                        r'<%s\s*/>|<%s\s*>.*?</%s\s*>' % ((c['function']['name'],) * 3),
                        '', clean, flags=re.S)
                message['content'] = clean.strip()

        # 3) 落库 assistant 消息
        try:
            S.append_message(session_id, 'assistant',
                             message.get('content') or '',
                             tool_calls=calls or None)
        except Exception:
            traceback.print_exc()

        history.append(_assistant_to_chat(message))

        if not calls:
            end_status, end_reason = E.END_OK, ''
            break

        # 4) 执行工具（逐个，串行；并发留给以后按需加）
        for tc in calls:
            call_id = tc.get('id') or ''
            fn = tc.get('function') or {}
            name = fn.get('name') or ''
            args = _parse_args(fn.get('arguments'))
            yield E.ev_tool_call(call_id, name, args)

            # 同一种产出工具最多**成功**执行 2 次。实测模型会盯着 doc_check 的分数
            # 一版一版重写（改三版、甩三张文件卡、40 秒才收尾），用户要的
            # 是能用的稿子，不是无限逼近满分。
            # 注意计的是「生成过几版文件」，不是「调用过几次」：两次都因为参数
            # 截断/大纲解析失败而没产出，第三次手写大纲本该放行
            # （2026-12-05 实测被旧逻辑拦下，用户一份文件都没拿到）。
            if name in _FILE_TOOLS:
                _n = file_tool_calls.get(name, 0)
                if _n >= 2:
                    msg = (f'本轮已经用 {name} 生成过 {_n} 版文件，不再重复执行。'
                           f'现在停手：把最终文件路径和 3-6 行交付说明写出来。'
                           f'用户要改稿会另说。')
                    yield E.ev_tool_result(call_id, name, 'error', msg, 0)
                    try:
                        S.append_message(session_id, 'tool', 'ERROR: ' + msg,
                                         tool_call_id=call_id)
                    except Exception:
                        traceback.print_exc()
                    history.append({'role': 'tool', 'tool_call_id': call_id,
                                    'content': 'ERROR: ' + msg})
                    continue

            raw_err = _strip_raw_args(name, args, call_id)
            if raw_err:
                result_content = 'ERROR: ' + raw_err
                yield E.ev_tool_result(call_id, name, 'error', raw_err, 0)
            else:
                tr = None
                for kind, payload in _run_tool_with_progress(name, args, unattended):
                    if kind == 'progress':
                        yield E.ev_progress(payload, name)
                    else:
                        tr = payload
                if tr is None:
                    tr = registry.invoke(name, {'__invalid__': 1}, unattended=unattended)
                result_content = (tr.content if tr.status == 'ok'
                                  else f'ERROR: {tr.error or tr.status}')
                yield E.ev_tool_result(call_id, name, tr.status,
                                       tr.summary(), tr.elapsed_ms)
                if tr.status == 'ok' and name in _FILE_TOOLS:
                    # 先记下来，收尾时统一发文件卡：模型可能改三版，
                    # 三张卡甩给用户只会让人不知道点哪个。
                    got = _extract_files(tr.content, since=started)
                    if got:
                        file_tool_calls[name] = file_tool_calls.get(name, 0) + 1
                    for fp in got:
                        if fp not in produced:
                            produced.append(fp)
                try:
                    conn = S.get_conn()
                    with S._lock:
                        conn.execute(
                            'INSERT INTO tool_runs(session_id, message_seq, name, args,'
                            ' result, status, elapsed_ms, created_at)'
                            ' VALUES(?,?,?,?,?,?,?,?)',
                            (session_id, 0, name,
                             json.dumps(args, ensure_ascii=False)[:4000],
                             result_content[:8000], tr.status,
                             tr.elapsed_ms, int(time.time())))
                        conn.commit()
                except Exception:
                    traceback.print_exc()

            # 回灌工具结果
            try:
                S.append_message(session_id, 'tool', result_content,
                                 tool_call_id=call_id)
            except Exception:
                traceback.print_exc()
            history.append({'role': 'tool', 'tool_call_id': call_id,
                            'content': result_content})
    else:
        end_status, end_reason = E.END_MAX_STEPS, f'达到步数上限 {max_steps}'

    # 5) 交付验收。判成交付却没有文件时，把对话正文兜底落成文件（宁可排版朴素，
    #    也不让用户拿到一段贴不进 Word 的文本）；有文件就校验能不能用。
    #    这是「输出格式约束」的最后一道闸，不依赖模型自觉。
    if end_status != E.END_ERROR:
        try:
            verdict = DL.enforce(contract, produced, ''.join(answer_parts))
        except Exception:
            traceback.print_exc()
            verdict = {}
        vpath = verdict.get('path') or ''
        # 同一扩展名只发最新一版，旧版留盘但不推给用户
        emit: dict[str, str] = {}
        for fp in produced + ([vpath] if vpath else []):
            try:
                if not os.path.isfile(fp):
                    continue
            except OSError:
                continue
            ext = os.path.splitext(fp)[1].lower()
            # 同一扩展名只推一版：优先主交付物（不是「对比稿」这类附表），再比时间。
            from agent.delivery import is_byproduct as _byp
            old = emit.get(ext)
            if old is None or (_byp(old) and not _byp(fp)) or \
                    (_byp(old) == _byp(fp) and os.path.getmtime(fp) > os.path.getmtime(old)):
                emit[ext] = fp
        for fp in emit.values():
            yield E.ev_file(fp, os.path.basename(fp),
                            os.path.splitext(fp)[1].lstrip('.'))
        q = verdict.get('quality') or {}
        score = q.get('score')
        show = (bool(verdict.get('materialized')) or not verdict.get('ok')
                or bool(verdict.get('problems'))
                or (score is not None and score < 90)
                # 模型经常调完工具就收尾，一个字都不说。这时交付卡就是全部回复，
                # 没有交付说明用户不知道生成了什么、在哪。
                or len(''.join(answer_parts).strip()) < 120)
        note = verdict.get('note') or ''
        if note and show:
            yield E.ev_text_delta(note)
            try:
                S.append_message(session_id, 'assistant', note)
            except Exception:
                traceback.print_exc()

    elapsed = int((time.time() - started) * 1000)

    # 收尾：对话够长就把老轮次压成摘要，给下一轮腾窗口。
    # 摘要失败不影响本轮结果，所以整体兜住异常。
    try:
        from agent import memory
        memory.maybe_summarize(session_id)
    except Exception:
        traceback.print_exc()

    if total_prompt or total_completion:
        yield E.ev_usage(total_prompt, total_completion)
    yield E.ev_run_end(run_id, end_status, end_reason, steps=steps, elapsed_ms=elapsed)


def run(session_id: str, user_text: str, **kw):
    """公开入口：外面包一层「有活在跑」的标记，无论怎么结束都删掉。

    一份长文档要串行写 6 章、跑 4-8 分钟，这期间 /health 偶尔超时，
    健康守护会连杀两次当成挂了，用户的重活就这么没了（2026-12-05 实测）。
    所以起轮时写标记，守护看到有活就不重启。

    标记必须用 try/finally 删：只在正常收尾时删过一次，客户端中途断开
    （SSE 关流、手机切网、浏览器刷新）时生成器被关闭，后面那段收尾根本执行不到，
    留下一个假「正在跑」，守护就不敢重启一个真挂了的进程（最多拖 30 分钟才超期）。
    """
    mark = _mark_run_start('run_' + uuid.uuid4().hex[:16])
    try:
        for ev in _run(session_id, user_text, **kw):
            yield ev
    finally:
        _mark_run_end(mark)


def run_text(session_id: str, user_text: str, **kw) -> str:
    """便捷入口：跑一轮，只取最终正文（IM、脚本、测试用）。"""
    return E.collect_text(list(run(session_id, user_text, **kw)))
