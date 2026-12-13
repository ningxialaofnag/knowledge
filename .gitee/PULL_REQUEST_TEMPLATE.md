<!-- 提 PR 之前：先开 Issue 说一声要改什么；跑一遍 pytest；别夹带无关的格式化改动。 -->

## 这个 PR 解决什么

<!-- 关联 Issue：Fixes #123 -->

## 改了什么

-
-

## 怎么验证的

<!-- 命令、输出、截图。指不到一条命令输出或一行日志的，先别提交。 -->

```
./venv/bin/python -m pytest tests -q
```

## 自查清单

- [ ] 先开过 Issue，说清了要改什么
- [ ] `./venv/bin/python -m pytest tests -q` 通过
- [ ] 自己跑过这个功能，不是“理论上应该行”
- [ ] 没有提交 `data/ logs/ models/ dist/` 和任何 Key、令牌、真实文档
- [ ] 新依赖已写进 `requirements-*.txt`，并在 `THIRD-PARTY-NOTICES.md` 补了一行
- [ ] 路径处理走 `docroots.py`，没有自己拼 `os.path.join`
- [ ] 没改动与本次无关的文件

## 备注

<!-- 有什么取舍、还没做的、需要我确认的，写在这里。 -->
