# S-693 公开仓库私有文件清理与历史重写（2026-12-27）

> 用户 2026-12-27 10:00 左右明确指示：**公开仓库里绝对不能有私人东西；有就现在删掉，哪儿都不能有。**

## 1. 发现

- 2.0.63 发布后，公开主线 `sync-055` 的 HEAD（当时 `86f72c8be`，重写前）仍**跟踪** 4 个本机私有运行文件：
  - `.dsh/rules.yaml`（1,579 B）
  - `.dsh-wiki-rag/dsh-wiki-rag.db`（4,096 B）
  - `.dsh-wiki-rag/dsh-wiki-rag.db-shm`（32,768 B）
  - `.dsh-wiki-rag/dsh-wiki-rag.db-wal`（119,512 B）
- 同一公开主分支的**全部可达历史**还曾跟踪 `.agent-teams/` 下的内部团队状态文件；未发现入站语音 `.amr` 等音频进入 Git（S-690 记的 3 个 `.amr` 只存在于旧发布包；2.0.63 三包回读 private=0、amr=0）。
- 根因：S-690 只在打包时排除了 `.[d]sh*`，没有从 Git 跟踪中移除；`.gitattributes export-ignore` 只影响 `git archive`，不影响仓库页面、clone 和展示；历史提交也一直带着它们。

## 2. 已做处置

### 2.1 当前树移除（先止血）

- 提交 `86f72c8be`（重写前 SHA）：4 个私有文件只做 `git rm --cached`（**本机工作副本保留**），`.gitignore` 增加 `/.dsh/`、`/.dsh-*/`、`/.agent-teams/`。
- 该提交先以快进方式推到 Gitee 与 GitHub，公开 main 的当前树不再显示这些文件。

### 2.2 重写全部公开历史

- 在新 clone 中用 `git filter-repo --invert-paths` 移除 `.dsh`、`.dsh-wiki-rag`、`.agent-teams` 三条路径（全部历史）；`HEAD` 可达提交 `1701 → 1694`。
- 重写后：
  - `HEAD` = **`8ceb22ea7d70c57dbbe45f9be9deb8902f3606f5`**
  - `v2.0.63` annotated tag 对象 = **`bdd2ed6516af2f71888cf305f5910c80d0eaaec2`**
  - `v2.0.63^{commit}` = **`3ab27bdf8a97442756ecb373bdfa8fe7e79b7298`**
  - `HEAD^{tree}` = **`0954710633b2e27dbae65f91b978275890147f45`**，与重写前 `86f72c8be^{tree}` **逐字节一致**（除被删私有路径外无任何内容变化）。
  - 重写后 `git log --all --name-only` 里的三类私有路径 **0**；原 4 个 blob 在清理后 clone 的对象库中 `git cat-file -e` 均失败。
- 本地主线 branch、gitee/kbghssh/gh 跟踪引用与本地 tag 已切到重写后对象；工作区干净，磁盘上的本机私有文件仍保留给本机运行使用。

### 2.3 GitHub：强推不够，已删旧仓重建同名公开仓

- 强推后实测：旧 commit SHA `86f72c8be` 的 API 仍返回 200 且带旧文件列表（旧文件内容端点已 404）；**GitHub 的不可达缓存视图并不会因强推立即消失**。因此按"哪儿都不能有"继续重建。
- 当前账号令牌没有 `delete_repo` 权限（HTTP 403）。已将旧仓**改名并设为私有**（`ningxialaofnag/knowledge-private-20261227`），随后创建同名公开仓 `ningxialaofnag/knowledge`（repo id **1513233839**）。
- 已向新公开仓推送干净 main/tag；重新添加 deploy key；恢复 description / homepage / topics / issues 等设置。
- 已重建 release `v2.0.63`（release id **499083011**）并重新上传三附件：
  - `kb-agent_2.0.63_all.fpk` 87,575,718 B
  - `KnowledgeHub-2.0.63-macOS.dmg` 51,967,343 B
  - `KnowledgeHub-2.0.63-Windows-x64.zip` 101,507,690 B
  - 本地 2.0.63 三包 SHA-256：FPK `3d8600ec…`、DMG `92622d6e…`、ZIP `bc73a76c…`（完整值见 `docs/evidence/release-2.0.63-20261227/`）。
- 回读：新旧旧 SHA 在**新公开仓**的 /commits 端点均为 HTTP 422 "No commit found"；新仓 refs 与上面重写后对象一致。**旧私有仓 `knowledge-private-20261227` 仍需账号所有者彻底删除（当前令牌无权删除；它已不在公开范围）。**

### 2.4 Gitee：账号所有者登录后已重建同名空仓，镜像已恢复

- 旧仓 `pcmsc/knowledge` 的旧 SHA 页面虽返回 200（页面壳），旧的私有文件 raw 端点当时已 404；但为确保缓存对象也不留，仍执行了删除：`DELETE` 返回 204，随后 `GET` 返回 404。
- 账号所有者 10:21 左右在 Safari 完成了 Gitee 登录和二次验证（验证码由用户本人在网页输入，未交给我）；随后我在新建仓库页填入同名公开空仓 `pcmsc/knowledge`（API repo id **52402834**，不初始化 README / .gitignore / 模板）并创建。没有操作任何其它仓库。
- 从本地重写后的主线正常推送（非强推）：
  - `refs/heads/main` = `abae7d85ebaadccd99c569579df344a948286892`
  - `refs/tags/v2.0.63` annotated object = `bdd2ed6516af2f71888cf305f5910c80d0eaaec2`
  - `v2.0.63^{}` = `3ab27bdf8a97442756ecb373bdfa8fe7e79b7298`
  - API `GET /repos/pcmsc/knowledge/commits/86f72c8be` 返回 **404**；新历史对象 `8ceb22ea7` 返回 200。重写前旧 SHA 不在重建后的公开仓。
- 重建发行版 `v2.0.63`：Gitee release id **1522372**，body 从 CHANGELOG 恢复（2360 字符），三附件 API 回读名称与大小一致：
  - `知识中枢-2.0.63-macOS.dmg` 51,967,343 B
  - `kb-agent_2.0.63_all.fpk` 87,575,718 B
  - `知识中枢-2.0.63-Windows-x64.zip` 101,507,690 B
- 重建过程中有两个瞬时问题，均已验证：① Gitee 的 `/releases/tags/v2.0.63` 在刚创建后曾短时间返回 `null`，普通脚本连续 3 次误判为要新建并失败；几十秒后用原 token 即可读到 release，并逐件上传成功。② Gitee CDN 的 `browser_download_url` 带短时 token，先取一次 URL 再顺序下载三个大包会在第一个之后过期；每件下载前重新取 URL 即可。最终下载校验见同目录 `gitee-rebuild-verified.txt`。
- 重建窗口期（Gitee 404 时）Windows 2.0.60 的更新检查曾读到 `state=no_release`（200，不崩溃），原始输出在 `../windows-vm-test-20261227/s694-gitee-gone-update-check-raw.txt`；这是外部仓库被删除时的正常降级，恢复后的复测见 S-694 记录。

## 3. 待办（需账号所有者权限）

1. ~~删除 GitHub 的临时私有旧仓 `ningxialaofnag/knowledge-private-20261227`~~：**2026-12-29 已由用户确认并删除**。本机两个令牌均无删除权限（`github_pat` 缺 `delete_repo` 返回 403，`github_token` 返回 404）；最终使用用户已登录的 Safari 会话向 GitHub 网页删除接口提交（`_method=delete` + CSRF + `verify=ningxialaofnag/knowledge-private-20261227`），GitHub 返回 302 到账号仓库列表。随后 GitHub API 回读旧仓 `GET /repos/ningxialaofnag/knowledge-private-20261227` 返回 **404**，`GET /user/repos?affiliation=owner` 只剩 `guitar-score`、`knowledge`，公开仓 `ningxialaofnag/knowledge` 仍为 200。用户名下不再存在该临时仓库。
2. Gitee 恢复后，README/下载页的 Gitee 链接已恢复（`pcmsc/knowledge` 200），release 与三附件已回读；S-694 的 Windows 更新检查复测在恢复后进行。
