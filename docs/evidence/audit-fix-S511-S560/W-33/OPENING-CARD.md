# W-33 / S-542 开工卡

- 分支 `sync-055`，开工 HEAD `2bd44538`（W-32 / S-541），工作区干净。
- 铁律：只做当前项目方案、手册、计划及用户明确批准范围内工作；范围外只登记，不顺手修；不动 NAS/生产/配置/版本/发布，不重启服务。
- 本步范围仅 W-33 / S-542：只有包内 LICENSE 文件、无 frontmatter license 的技能，安装分析/响应/元数据落库许可非空：尽力识别 SPDX，无法识别记录“包内 LICENSE（未识别 SPDX）”并保留 declared；无许可包仍拒；UI/响应同源非空。
- 拟改：`langbot/pkg/product/skill_install.py` `_validate_package_meta` 读取 LICENSE 文本（`_analyze_archive` 传入解码文本），`_detect_license_from_texts` 识别 MIT/Apache/BSD/GPL/LGPL/MPL/ISC/Unlicense/CC0/CC-BY 等否则 fallback；新增 license_source 并在安装响应透出；`tests/product/test_skill_install.py` 更新 MIT 文件用例并加无法识别回退用例（含 meta install 落库）。不改其他安装流程/安全边界。
- 明确不做：不改 frontmatter license 路径的判定/错误码、不改缺许可本地自用确认与拒绝策略、不改 W-02 信任校验安装链路、不新增依赖/UI 页面或服务。
- 验收：先红后绿；许可/安装定向回归；ruff；全量 `kb-next/scripts/check.sh`。
