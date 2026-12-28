"""产品界面中文标签（只负责显示，内部 ID/值不变）。

用户 2026-12-21：工具栏、插件与“Skill”选择必须显示中文，底层仍映射英文
工具/技能 ID；各写作角色加载什么技能、选什么技能都用中文。此模块提供
统一的中文显示名，API 把它们随载荷返回，前端只做展示，保存时仍提交原值。
"""

from __future__ import annotations

from typing import Mapping

# 30 个产品 Host 工具（与 writing.ROLE_ALLOWED_TOOLS / webchat._default_chat_tools 对齐）。
TOOL_LABELS: dict[str, str] = {
    'kb_conv_search': '对话记录检索',
    'kb_search': '知识库检索',
    'kb_ingest': '知识入库',
    'kb_stats': '知识库统计',
    'kb_list_folders': '知识库目录',
    'doc_read': '读取文档',
    'doc_write': '写文档',
    'doc_long_write': '写长文档',
    'doc_revise': '修订文档',
    'doc_render': '渲染文档',
    'doc_from_template': '按模板生成文档',
    'doc_template_list': '文档模板列表',
    'doc_template_outline': '文档模板大纲',
    'doc_add_image': '文档插图',
    'doc_check': '公文格式检查',
    'doc_rules': '公文规范',
    'pdf_write': '生成 PDF',
    'ppt_write': '生成 PPT',
    'xlsx_write': '生成 Excel',
    'diagram_make': '生成图表',
    'skill_list': '技能列表',
    'skill_load': '加载技能',
    'skill_read_file': '读取技能文件',
    'skill_install_url': '安装技能链接',
    'skill_search_candidates': '搜索技能候选',
    'activate': '激活技能',
    'std_check': '标准核验',
    'web_search': '联网搜索',
    'profile_get': '读取单位信息',
    'profile_set': '保存单位信息',
}

ROLE_GROUP_LABELS: dict[str, str] = {
    'prep': '写前角色',
    'workflow': '写作角色',
    'chat': '对话助手',
}

# 八个角色的唯一中文显示名，与 writing_pipeline.PIPELINE_ROLES 保持一致。
ROLE_LABELS: dict[str, str] = {
    'draft': '起草',
    'initial': '结构审',
    'detailed': '事实审',
    'revise': '修订润色',
    'final': '终审',
}

PREP_ROLE_LABELS: dict[str, str] = {
    'interview': '需求访谈官',
    'plan': '方案架构师',
    'evidence': '证据资料官',
}

RUN_STATUS_LABELS: dict[str, str] = {
    'completed': '已完成',
    'failed': '失败',
    'running': '运行中',
    'waiting': '等待中',
    'pending': '待开始',
    'cancelled': '已取消',
    'skipped': '已跳过',
}

CASE_STATUS_LABELS: dict[str, str] = {
    'selfchecked': '已自检',
    'draft_gated': '起草未通过',
    'initial_reviewed': '结构审完成',
    'detailed_reviewed': '事实审完成',
    'final_reviewed': '终审完成',
    'revised': '已修订',
    'revision_failed': '修订失败',
    'final_passed': '终审通过',
    'final_failed': '终审未通过',
    'delivered': '已交付',
    'not_passed': '未通过',
}

FAILURE_STAGE_LABELS: dict[str, str] = {
    'draft': '起草',
    'flow': '流程',
    'review': '审校',
    'final': '终审',
}

DELIVERABLE_LABELS: dict[str, str] = {
    'docx': '定稿（Word）',
    'docx_fallback_md': '定稿（Markdown 回退；Word 生成失败）',
    'audit_xlsx': '合规差异核查表（Excel）',
    'audit_xlsx_fallback_csv': '合规差异核查表（CSV 回退；Excel 生成失败）',
    'pending_md': '待人工确认清单（Markdown）',
    'materials_md': '素材索引清单（Markdown）',
    'history_md': '修订历史（Markdown）',
    'notice': '未通过说明（Markdown）',
    'draft': '未通过稿（Markdown）',
    'review_md': '审校意见（Markdown）',
    'revised_docx': '修改稿（Word）',
    'revised_docx_fallback_md': '修改稿（Markdown 回退；Word 生成失败）',
    'polished_docx': '润色稿（Word）',
    'polished_docx_fallback_md': '润色稿（Markdown 回退；Word 生成失败）',
    'diff_md': '改动对照（Markdown）',
    'original_md': '原稿（Markdown）',
    'task_history_md': '审改记录（Markdown）',
    'task_notice_md': '任务未通过说明（Markdown）',
    'draft_md': '当前稿（Markdown）',
}

SKILL_SOURCE_LABELS: dict[str, str] = {
    'builtin': '内置',
    'user': '用户',
    'seed': '内置',
    'upload': '上传',
    'external': '外部',
}

SKILL_KIND_LABELS: dict[str, str] = {
    'writing': '写作',
    'office': '办公',
    'delivery': '质检',
    'interview': '访谈',
}


def tool_label(name: str) -> str:
    """返回中文标签；未知插件工具保留原名由调用方决定是否展示。"""

    return TOOL_LABELS.get(str(name or ''), '')


def tool_labels(names: list[str] | None = None) -> dict[str, str]:
    if names is None:
        return dict(TOOL_LABELS)
    return {str(name): tool_label(str(name)) for name in names}


def skill_source_label(value: object) -> str:
    return SKILL_SOURCE_LABELS.get(str(value or ''), '')


def skill_kind_label(value: object) -> str:
    return SKILL_KIND_LABELS.get(str(value or ''), '')


def labels_for_rows(rows: list[dict], key: str, mapping: Mapping[str, str]) -> None:
    """就地给行加 `<key>_label`，供前端优先显示中文。"""

    for row in rows:
        row[f'{key}_label'] = mapping.get(str(row.get(key) or ''), '')
