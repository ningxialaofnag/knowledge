"""extlib — 外部采集库（行业标准 std / 学术文献 lit）。

与私有库物理隔离：数据写在同一 LanceDB 的 ext_std / ext_lit 两张表里，
状态、日志、runs.json 落在 <DATA_DIR>/extlib。只调用 wiki_engine 的
get_db / get_model / chunk_text，不修改原有检索与向量库代码。

模块：
- config    分类定义、库开关、定时策略（页面可改）
- store     两表入库/检索/版本管理/列表/删除/统计
- fetcher   https 抓取、超时重试、去付费墙、ghproxy、HTML/PDF 转文本
- sources   5 个预置源（openstd / nea / sgcc / github / arxiv）
- collector 采集调度（增量、失败重试、runs.json、日志）
- zh        外文条目中英对照（译述作为额外切片写回同一 doc_id）
- kpage     把采集条目编译成知识页（写 KPAGE_DIR，站内 Wiki/图谱/问答共用）
- review    审核薄封装（列表/通过/删除/标记）
"""
