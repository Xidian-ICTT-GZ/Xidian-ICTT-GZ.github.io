# Xidian-ICTT-GZ.github.io
The Homepage of the ICTT Lab-Guangzhou, Xidian University

[https://xidian-ictt-gz.github.io](https://xidian-ictt-gz.github.io)

## 学生页「团队影像」

### 日常更新只需一条命令

把可公开的照片放入 `imgs/student-gallery/`，可以使用子文件夹。支持 JPEG、PNG、WebP、GIF 和 AVIF（取决于 Pillow 的解码支持）。在仓库根目录执行下面的命令。

```sh
python3 tools/publish_student_gallery.py
```

看到「线上图廊已更新」后，刷新[团队成员页](https://xidian.work/students.html)即可。本地双击 `students.html` 也能看到更新。无需另跑本地脚本、手写文件名或提交照片到 Git。

**首次准备**　安装 Pillow（`python3 -m pip install Pillow`），并使用能在本仓库发布 Release 和运行 Actions 的 GitHub 账号。脚本优先使用环境变量 `GH_TOKEN` 或 `GITHUB_TOKEN`，也可使用 Git 已保存的 HTTPS 登录凭据。

**请保留完整的本地照片目录。** 每个 Release 都包含当前目录中的全部公开照片。删除照片再发布，线上也会移除该照片。换电脑或新克隆仓库时，先从原电脑复制完整的 `imgs/student-gallery/`（含隐藏文件）。此目录由 Git 忽略。

### 发布时脚本会做什么

1. **识别新增和替换。** 脚本按相对路径和文件内容识别变动，发布成功后更新本地记录 `imgs/student-gallery/.gallery-published.json`。如果缺少这份记录，脚本会先比对线上索引中的图片标识。替换同名照片能被识别，单纯修改文件时间不会触发压缩。已发布且未变的原图即使超过 2 MB 也保持原样。
2. **压缩超过 2 MB 的新照片。** 上限为每张 2,000,000 字节。脚本先调整 JPEG 质量，必要时再等比缩小尺寸。符合上限的本地文件保持原样。超限的 JPEG 保留原文件名，其他超限格式转为同名 `.jpg`，取首帧、透明处填白。遇到重名冲突时，先给照片改名再重试。
3. **检查黑图并备份。** 脚本检查新增或替换的原图、压缩结果、公开大图和缩略图。整批检查通过后，才把需要替换的原件备份到 `imgs/student-gallery/.originals/<发布版本>/`，再将压缩版放回图廊。隐藏目录不会进入轮播或 Release。确认照片合适后，可将备份移到其他存储位置。
4. **更新本地与线上图廊。** 脚本更新离线索引和缩略图，把公开大图（最大 1200 × 900）、缩略图（640 × 480）和索引打包成 `student-gallery.zip`，上传至 [GitHub Release](https://github.com/Xidian-ICTT-GZ/Xidian-ICTT-GZ.github.io/releases)，再启动 GitHub Actions 部署。公开图片均为静态 JPEG，浏览器按需加载。

若上传失败，已压缩的本地照片和备份会保留。解决网络或登录问题后重新运行命令即可。若 Release 已发布但页面未更新，可到 [Actions](https://github.com/Xidian-ICTT-GZ/Xidian-ICTT-GZ.github.io/actions) 查看进度。若启动部署失败，可选择 `Deploy Xidian lab website` → `Run workflow`，使用 `main` 分支重新部署。

### 只在本地预览（可选）

如果只想预览，下面的命令仅刷新本地索引和缩略图，不压缩原图、不执行发布检查，也不上传。

```sh
python3 tools/update_student_gallery.py
```

等终端显示「学生图廊已更新，共 N 张照片」，双击 `students.html` 或刷新已打开的页面。图廊以 4:3 显示缩略图，悬停只暂停当前行，点击可查看大图。未更改的缩略图从 `.gallery-cache/` 复用。仅本地预览时，macOS 也可用系统自带的 `sips` 生成缩略图。

每次打开或刷新页面，图廊都会随机打乱照片并均匀分配到各行。每张照片只分配到一行，各行使用相同的循环周期，相邻行反向滚动。照片充足时，图廊会铺开到较宽的展示区。照片较少时，同一张照片可能在一行的两端各露出一部分。照片少于八张时，页面会减少行数，让每条滚动行至少有两张照片。

### 黑图修复与排查

部分手机 JPEG 带有 HDR 辅助图，直接用 `sips` 缩放曾产生全黑图片。发布脚本使用 Pillow 读取主图、校正方向，并重新解码检查生成的 JPEG。若至少 99.5% 的像素亮度不超过 8（满值 255），脚本会报告可疑文件及处理阶段，并在替换本地照片和上传前停止。损坏或无法解码的图片也会中止发布。

遇到「疑似黑图」时，先打开提示的原图。若确为坏图，请替换或移出图廊。若是极暗的夜景或带 HDR 的手机照片，请确认画面，必要时调整亮度并重新导出为普通 sRGB JPEG，再运行发布命令。黑图检测是亮度筛查，不能判断照片内容是否正确。

如果本地预览仍看到黑图，可按下面的顺序排查。

1. 点击照片并选择「查看大图」。如果本地原图也发黑或打不开，换一份能正常打开的原图，再运行更新命令。
2. 如果原图正常，先执行更新命令并刷新。若缩略图仍发黑，把 `imgs/student-gallery/.gallery-cache/` 改名为 `.gallery-cache-backup/`，再运行更新命令，让脚本从头生成缓存。
3. 如果重建后只有个别照片仍发黑，可把那张原图重新导出为普通 sRGB JPEG，放回照片目录后再次更新。

### 常见情况

- 页面提示「请运行 tools/update_student_gallery.py 生成本地照片索引」时，执行上面的更新命令，再刷新页面。
- 新照片未出现时，先确认照片位于固定目录或其子目录内，再检查更新命令输出的照片数量。
- 右上角显示「播放轮播」时，点击即可开始。系统开启「减弱动态效果」时，图廊默认等待手动播放。

### 可选的本地预览服务

如果要在每次刷新时实时扫描照片，可安装 Pillow 后从仓库根目录启动预览服务。

```sh
python3 tools/student_gallery_server.py
```

在浏览器打开终端显示的地址。

## GitHub 推送超时怎么办

先正常执行 `git push`。如果通过 HTTPS 连接 `github.com` 超时，确认本机代理已开启，再用单次代理重试。

```sh
git -c http.proxy=http://127.0.0.1:4780 push
```

`4780` 是本机的 HTTP 代理端口，其他电脑请按实际端口替换。`-c` 只对本次命令生效，不修改全局或仓库配置，执行结束后无需还原。
