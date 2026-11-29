# 团团首批内容制作

目前有八本书、三套各 12 题的游戏、一套亲子翻牌活动和 24 条已配样音的互动语音。内容均处于草稿阶段。

| 内容 | 输入 | 设备格式 |
|---|---|---|
| 《团团的雨天邮局》 | `curriculum/stories/tuantuan/specials/rainy_post_office.story.json` | KPB2 v3，内容 ID 1011 |
| 《小猫，快回来！》 | `curriculum/pilots/come_back_cat.zh_draft.json` | KPB2，有声线性绘本 |
| 《数数动物》 | `curriculum/pilots/counting_animals.media.json` | KPB2，有声线性绘本 |
| 《动物怎么睡？》 | `curriculum/pilots/animal_sleep.edition.json` | KPB2，有声线性绘本，内容 ID 1302 |
| 《我的小花园》 | `curriculum/pilots/little_garden.edition.json` | KPB2，无字绘本配中文导读，内容 ID 1303 |
| 《坏脾气云》 | `curriculum/pilots/grumpy_cloud.edition.json` | KPB2，情绪共读，内容 ID 1304 |
| 《团团睡觉啦》 | `curriculum/stories/tuantuan/tuantuan_sleep.story.json` | KPB2，团团系列第 3 本，内容 ID 1003 |
| 《轮到谁推小车？》 | `curriculum/stories/tuantuan/specials/turn_taking_wagon.story.json` | KPB2 分支绘本，内容 ID 1012 |
| 小车和叶子亲子翻牌 | `curriculum/games/turn_taking_wagon.activity.json` | 离线试玩，设备共玩使用内置四张翻牌 |
| 《邮局卡片》 | `curriculum/games/post_office_cards.lesson.json` | KPG1，内容 ID 20021 |
| 《听声找动物》 | `curriculum/games/animal_sounds.lesson.json` | KPG1，内容 ID 20022 |
| 《看图数一数》 | `curriculum/games/picture_count.lesson.json` | KPG1，内容 ID 20023 |
| 团团互动 | `curriculum/voice/tuantuan_content_pilot.draft.json` | 六场景逐句试听，审核后映射到语音槽 |

## 生成供成人审看的草稿

在仓库根目录执行。在线样音使用 Edge TTS 与 ffmpeg。每次生成请选择新目录。

```sh
python -m pip install -r tools/story_pack_requirements.txt
python -m pip install "edge-tts>=7.3,<8" "imageio-ffmpeg>=0.6,<1"

python -m tools.tuantuan_series build --story curriculum/stories/tuantuan/specials/rainy_post_office.story.json --output research_content/pilot/books --tts edge
python -m tools.learning_live_bookdash_pilot --narration edge --output-dir research_content/pilot/bookdash

python -m content_pipeline.cli check-game --input curriculum/games/post_office_cards.lesson.json
python -m content_pipeline.cli tts-game --input curriculum/games/post_office_cards.lesson.json --output-dir research_content/pilot/post_audio
python -m content_pipeline.cli stage-game --input curriculum/games/post_office_cards.lesson.json --audio-map research_content/pilot/post_audio/audio_map.json --output-dir research_content/pilot/post_game
python -m content_pipeline.cli make-game-review-packet --stage-dir research_content/pilot/post_game
```

《雨天邮局》有 9 页。第 2 页的两个选项分别到第 3 页和第 5 页，两条路都在第 7 页合流。重点看黑白下的圆卡、方卡和角色轮廓，试听两项分支选择。睡前自动读的路线经过第 3、4 页。按本页的主题审阅流程完成审核和打包。

《小猫，快回来！》在 `bookdash/staged/review/index.html` 提供原图转换、黑白和四灰预览及逐页样音。正式分发前按 [Book Dash 复用指南](https://bookdash.org/re-using-the-book-dash-content/) 核对署名、可见标志、改编说明及单独的录音许可。制作步骤见 [Book Dash 试点流程](LEARNING_CAT_PILOT_LIVE.md)。

《邮局卡片》在 `post_game/review/index.html` 显示 3 道形状匹配、5 道计数和 4 道大小比较。大小题同一形状的选项共用中性标签，对应不同大小图标。审核后可按 [KPG1 审核流程](LEARNING_MATH_REAL_VOICE_REVIEW.md) 构建，并可用 `games/default.kpg` 在现有固件上试用。

## 六场景互动语音

问候、照顾、故事、游戏、亲子一起、返回与晚安各四句。按原稿顺序用 Windows 本地普通话语音生成 24 kHz 单声道 PCM16 草稿。每句对应独立音频与哈希，`开始审阅.html` 提供逐句试听。审核模板包含候选哈希、24 个逐句审核项和音源使用条件确认。后续接入设备时按触发场景核对语句，再映射到实际语音槽。

```sh
python -m tools.tuantuan_voice_review --output-dir research_content/pilot/interaction_voice --zip research_content/pilot/interaction_voice.zip
```

## 回归

```sh
python -m unittest discover -s tests -p "test_learning_content_tuantuan_pilot.py" -v
```

回归用临时目录内的测试音调验证两种包。草稿中的图片和语音仍需人工检查，实体墨水屏、TF 卡和音量需要上板验证。

## 第三本绘本《数数动物》

```sh
python -m tools.learning_live_counting_animals --output-dir research_content/pilot/counting_animals
```

工具按 [Storybooks Canada 普通话版](https://www.storybookscanada.ca/stories/zh/0327/) 的页序，使用正文和原声对应的 02–09 号文件。正文来自固定的 Global ASP 提交，插画来自固定的 GSN Imagebank 提交，八段原声来自该作品页引用的 MP3。每个上游文件均按 `curriculum/pilots/counting_animals.media.json` 核对 SHA-256。录音按现有格式转为 24 kHz 单声道 PCM16。来源标为 CC BY 3.0，朗读是 Zhuo Sun。

输出的 `staged/review/index.html` 可逐页试听，`staged/upstream-media.json` 记录上游图像与声音，`staged/review.template.json` 关联本次候选哈希。优先检查第 1–3 页能否分清可数对象。第 4–7 页插画较密，亲子活动侧重看图和听故事。人工核对每页、录音和许可后，沿用已有 `build-book` 流程。

对《小猫，快回来！》和《邮局卡片》可运行 `content_pipeline.cli make-review-template`，选择相应的 `--kind book` 或 `--kind game` 并传入草稿目录。模板全为待审核，音源需要额外确认时会列出 `voice_terms_cleared`。原创《雨天邮局》沿用系列绘本的逐页试听和分支审核流程。

## 第四本绘本《动物怎么睡？》

从 `curriculum/pilots/animal_sleep.edition.json` 的 `download_url` 取得原版电子书镜像，保存在本地。工具先比对完整 PDF 的 SHA-256，再提取封面和十二个故事跨页的无字插画，同时保留 Book Dash 标志。制作使用 PyMuPDF 以及本页前面的 Pillow、Edge TTS 和 ffmpeg。

```sh
python -m pip install PyMuPDF
python -m tools.learning_live_animal_sleep --source-pdf path/to/how-do-you-sleep.pdf --output-dir research_content/pilot/animal_sleep --zip research_content/pilot/animal_sleep.zip
```

从输出目录的 `开始审阅.html` 打开三条睡前共读提示和逐页预览。13 段中文旁白覆盖封面和正文，最后一页显示原书署名。成人逐页核对文字、图像、发音及音源条款，完成对应候选哈希的审核记录后可沿用现有 `build-book` 与 USB 写卡流程。 [Book Dash 原书](https://bookdash.org/books/how-do-you-sleep/) · [复用指南](https://bookdash.org/re-using-the-book-dash-content/)

## 第五本绘本《我的小花园》

从 `curriculum/pilots/little_garden.edition.json` 的 `download_url` 获取指定电子书镜像。工具核对整本 PDF 的 SHA-256，保留十二个无字故事跨页，在重排封面添加中文书名并保留 Book Dash 标志。封面和正文共 13 段导读使用 Windows 自带的普通话语音 `Microsoft Huihui Desktop`，语音生成可离线运行。

```sh
python -m tools.learning_live_little_garden --source-pdf path/to/my-little-garden.pdf --output-dir research_content/pilot/little_garden --zip research_content/pilot/little_garden.zip
```

输出的 `开始审阅.html` 包含共读提示及三图排序。逐页预览提供黑白、四灰和实际待审音频。正文通过原图的颜色通道差异增强灰度轮廓，重点查看第 7 页的种子与泥土、第 9 页的水滴，以及第 13 页的植物与背景。原书是无字绘本，LCIR1 记录的中文内容属于新增导读。成人核对后沿用已有的 `build-book` 和 USB 写卡流程。 [Book Dash 原书](https://bookdash.org/books/my-little-garden/) · [无字书共读资料](https://bookdash.org/book-dash-wordless-books/)

## 第六本绘本《坏脾气云》

工具从官方在线读本读取封面和十二幅故事跨页，逐一核对 `curriculum/pilots/grumpy_cloud.media.json` 中的 SHA-256，重排中文封面及正文，并在墨水屏转换前增强画面的灰度轮廓。封面保留 Book Dash 标志，署名页记录原书创作者和中文改编。封面和正文共 13 段样音由 Windows 自带的普通话语音 `Microsoft Huihui Desktop` 生成。

```sh
python -m tools.learning_live_grumpy_cloud --output-dir research_content/pilot/grumpy_cloud --zip research_content/pilot/grumpy_cloud.zip
```

如已缓存原图，可把清单中的 JPEG 和标志 SVG 以原文件名放在同一目录，并传入 `--source-dir`。打开 `开始审阅.html` 可逐页试听、对照角色表情，并查看三条共读提示。建议重点看第 5 页和第 12 页的眉毛与嘴角，以及第 13 页的结尾措辞。成人核对后沿用已有的 `build-book` 和 USB 写卡流程。 [Book Dash 原书](https://bookdash.org/books/grumpy-cloud/) · [复用指南](https://bookdash.org/re-using-the-book-dash-content/)

## 第七本绘本《团团睡觉啦》

保留团团系列第 3 本和线性六页。用 Windows 自带的普通话语音生成慢速短句，按脚本插入句间停顿、轻水滴和轻呼噜。第三页把收玩具写进正文，普通阅读另有娃娃和小球的喜好互动，两项都接到同一页。

```sh
python -m tools.tuantuan_series build --story curriculum/stories/tuantuan/tuantuan_sleep.story.json --output research_content/pilot/bedtime-source --tts windows-sapi
python -m tools.tuantuan_bedtime prepare --book-dir research_content/pilot/bedtime-source/tuantuan_sleep --output-dir research_content/pilot/bedtime --zip research_content/pilot/bedtime.zip
```

打开 `开始审阅.html`，可按 2.5 秒页间停顿连听，或逐页试听，查看对应的睡前低对比、普通四灰和黑白回退预览。第三页单独试听题干和两项名称。页面内的停顿和两处声效均提供时间标记。

成人完成审核并另存填写好的审核文件后，可构建正式绘本，再走免拔卡上传。

```sh
python -m tools.tuantuan_bedtime build --stage-dir research_content/pilot/bedtime --review path/to/adult-review.json --output-dir research_content/pilot/bedtime-release
python -m tools.tuantuan_usb_update --port COM10 upload research_content/pilot/bedtime-release/tuantuan_sleep.kpb
```

## 第八本绘本《轮到谁推小车？》

在第 2 页选择「先邀请」或「停一下」。分别走第 3–4 页和第 5–6 页，第 7 页合流。最后团团推到树下，小狗推到叶子旁，两人把车停好。睡前自动读沿用固件的第一个选项。正文、两项选路和三条共玩样音均使用 Windows 自带的普通话。

```sh
python -m tools.tuantuan_turn_taking prepare --output-dir research_content/pilot/turn_taking --zip research_content/pilot/turn_taking.zip
```

解压后打开 `index.html`。绘本可按两条路线逐页试听。离线试玩用两对小车和叶子卡，孩子先翻，每轮翻两张后换人，支持鼠标与键盘。板上从现有游戏菜单进入「记忆翻牌（4 张）」，拿拨轮轮流玩，牌面由固件抽取内置图案。

成人填写与候选哈希对应的绘本审核文件后，可生成设备版。

```sh
python -m tools.tuantuan_turn_taking build --stage-dir research_content/pilot/turn_taking --review path/to/adult-review.json --output-dir research_content/pilot/turn_taking-release
python -m tools.tuantuan_usb_update --port COM10 upload research_content/pilot/turn_taking-release/turn_taking_wagon.kpb
```

## 《听声找动物》和台架回归

```sh
python -m tools.learning_live_animal_sounds --output-dir research_content/pilot/animal_sounds
python -m tools.tuantuan_pilot_card --output-dir research_content/pilot/bench_card
```

《听声找动物》由猫、狗和麻雀三种真实录音出题，每种四题，小鱼只作图卡选项。录音来源、作者、许可、截取区间和原始 SHA-256 均在课程源文件内。中文提示和图卡名称使用待审样音。试听与答案在 `animal_sounds/staged/review/index.html`，候选签审模板与上一批使用同一流程。

`bench_card` 是独立的测试卡目录，三个游戏和原创分支书都使用合成测试音调。新卡默认启动 `animal_listen.kpg`，没有有效的 `active.txt` 时读取 `default.kpg`。在一次性卡副本上运行 `tests/cpp/test_tuantuan_pilot_card.cc` 的测试程序。程序会更改选包并损坏测试文件的一个字节，验证下次启动切换、运行中保持原包、读音频、答题、坏包回退和两个故事分支。构建和运行命令见 [学习内容 CI](../.github/workflows/learning-content-pipeline.yml)。

## 第三套题包《看图数一数》

第 1–5 题数积木并找圆点，覆盖 1–5。第 6–9 题数圆点并找积木。第 10–12 题用普通话读出数量和物件，请孩子找相应图卡。看图题的题干只说操作，听数题口播的数量与正确选项绑定校验。设备沿用现有的随机三题和选项打乱。

```sh
python -m tools.learning_live_picture_count --output-dir research_content/pilot/picture_count --zip research_content/pilot/picture_count.zip
```

打开 `开始审阅.html` 可分组逐题试听。支持用台架测试程序的第二个路径参数保存 12 张 `round-N.pbm`，然后重建审阅包时传入 `--frame-dir`，在包内查看固件在主机上渲染的单色画面。成人核对题目、合成语音和使用条件后，沿用现有发布命令。

```sh
python -m content_pipeline.cli build-game --stage-dir research_content/pilot/picture_count --review-file path/to/adult-review.json --output research_content/pilot/picture_count.kpg
python -m tools.tuantuan_usb_update --port COM10 upload research_content/pilot/picture_count.kpg
python -m tools.tuantuan_usb_update --port COM10 select picture_count
```

## 雨天邮局主题审阅与上板

完成本页前面的样音生成和游戏 staging 后，用一个目录交付两个内容的试听页。每次使用新目录。

```sh
python -m tools.tuantuan_post_office prepare --book-dir research_content/pilot/books/rainy_post_office --game-dir research_content/pilot/post_game --output-dir research_content/pilot/post_office_theme
```

打开 `post_office_theme/index.html`。成人分别查看绘本和游戏，再把两个 `review.template.json` 另存为独立审核文件。确认所有适用项和配音使用条件后，填写审核人，将 `status` 改为 `reviewed` 并将通过的项改为 `true`。提交后有修改时重新生成候选和审核记录。正式构建同时核验两个文件的候选哈希，并沿用固件现有的 KPB2 和 KPG1 格式。

```sh
python -m tools.tuantuan_post_office build --stage-dir research_content/pilot/post_office_theme --book-review path/to/book-review.json --game-review path/to/game-review.json --output-dir research_content/pilot/post_office_release
python -m tools.tuantuan_usb_update --port COM10 probe
python -m tools.tuantuan_usb_update --port COM10 upload research_content/pilot/post_office_release/books/rainy_post_office.kpb
python -m tools.tuantuan_usb_update --port COM10 upload research_content/pilot/post_office_release/games/post_office.kpg
python -m tools.tuantuan_usb_update --port COM10 select post_office
```

重启后检查串口 `PET_GAME_PACK` 的 `id=20021` 及书架是否读到正式绘本。拨轮中键进入故事，在第 2 页分别试选小鸟和小狗，确认两条路线走到同一结尾。进入游戏玩完一局，再试答错与退出。在串口和实际画面确认题包和绘本后，断网复测同样入口、播放和操作。卡上已有的台架测试书会显示「联调测试·雨天邮局」。

## 在板上选试点课程

通过 USB 安装经过审核的题包后正常重启。在团团首页转到游戏，进入双卡片图标的课程页。信封是《邮局卡片》，小狗是《听声找动物》，三个圆点是《看图数一数》。转动拨轮选卡，按下开始。回到游戏菜单可以直接玩另一门课。至少有一套通过开机校验，课程页才会出现。

| 图卡 | TF 卡文件名 | 内容 ID |
| --- | --- | --- |
| 信封 | `post_office.kpg`，兼容试点早期的 `default.kpg` | 20021 |
| 小狗 | `animal_listen.kpg` | 20022 |
| 三圆点 | `picture_count.kpg` | 20023 |

试点课程使用固定文件名和内容 ID。启动时打开各自的读取器并校验 CRC，单局结束后仍在队列里的反馈音频会按原课程播放。旧的脑力问答入口沿用 `active.txt`、默认包、内置题库的回退顺序。USB 的 `select` 只设置下次开机的常规问答包。新上传的试点包在重启后才进入课程页。

串口 `PET_PILOT_COURSES mask=7` 代表三套齐全。位值 1、2、4 分别对应邮局、动物和数数。选课后核对 `PET_GAME_START` 的内容 ID，逐门试听题干、选项、重试和收尾，再检查书架与 USB 探测。对于台架测试，`tests/cpp/test_tuantuan_pilot_card.cc` 覆盖开机选包、坏包过滤、内容 ID 核验和跨课程的音频编号隔离。

## 首批内容总览与互动语音

已生成的审阅 ZIP 放在同一输出目录时，可以生成统一入口。页面会核对 ZIP、候选与对应的待填审核模板。

```sh
python -m tools.tuantuan_review_index --outputs /path/to/outputs
python -m tools.tuantuan_voice_slots --markdown
```

互动语音的 [逐句路由草稿](../curriculum/voice/tuantuan_content_pilot.slots.json) 记录可复用的槽位、需补充的触发条件和亲子活动提示。游戏的重试及退场规则使用整包共享音频。需要区分做完一局、主动退出和超时的台词，应使用对应的独立触发条件。

### 三套题包的反馈语音

在「团团三门课-反馈语音审阅包」打开 `开始审阅.html`。保留原 36 道题及录音。《邮局卡片》有第 13 句重试提示，三套题包都有第 23 句退场语音。审核页分别写明播放条件。每门课的 `review.template.json` 与该课的新候选指纹绑定，原题包的审核文件不能用于加入语音后的版本。

成人核对题目、反馈语音和音源使用条件后，可在首批总览的「填写课程审核」逐课下载审核记录。把 `post_office.json`、`animal_listen.json` 和 `picture_count.json` 放在同一个审核记录目录。下面的命令校验三份审核和候选，全部通过后才生成正式题包目录。

```sh
python -m tools.tuantuan_course_release --stage-dir review-pack --review-dir adult-reviews --output-dir releases
```

保持生成的 `.manifest.json` 与各自的 KPG 放在一起，然后按 [批量安装说明](TUANTUAN_USB_UPDATE.md) 预检和传输。独立制作其他题包时，`stage-game --session-audio` 接受 `GAMESESSION1` JSON，其中包含 `lesson_uid`、`status`、`provider` 和按槽命名的 `clips`。每个槽提供 `path`、`spoken_text` 与 `sha256`。相对路径从 JSON 所在目录解析。

### 课程结算页与试听候选

从双卡片菜单进入的试点课程玩完一局后，显示循环箭头和小屋。默认选中循环箭头，按下会从同一套题库重新抽题。拨到小屋后按下可回首页，长按也可直接返回。60 秒无操作时返回首页。课程结果在进入结算页时写入，之后选择重玩或回家时不会重复写入。

第 14 句在墨水屏成功画出结算图卡后播放。原题包缺少完成录音时使用内置提示音。中途退出或答题超时仍用退场槽。含第 14 句的候选独立放在「团团三门课-结算语音审阅包」，需要带结算页的固件和该版本的审核记录。生成时向 `tools.tuantuan_game_voice_preview` 加上 `--with-completion`，使用新输出目录。

第 15、16 句分别只适用于答对形状配对题、答对数量为三的看图题。现有答对停留时间约 2.5 秒，短于这两句草稿的录音，后续接线需验证能完整播完。

### 六个亲子共玩

亲子共玩卡适用于现有固件游戏菜单。每张卡提供入口图标、可照读的家长开场和一项桌边延伸。覆盖找一样、数一数、四张记忆翻牌、摇树掉果子、白天黑夜和天气穿衣。

```sh
python -m tools.tuantuan_play_guide --output /path/to/outputs/团团六个现有玩法-亲子共玩.html
```

总览会链接同目录中的共玩卡。

## V10 启蒙课程与原创团团绘本扩充（6 门新课 + 6 本新绘本）

新增内容默认全部保持草稿待审状态（`review.status = "draft"` / `approved = false`），离线一键工具仅用于测试卡验证与生成成人审阅索引：

### 新增 6 门 3–5 岁 KPG1 结构化启蒙课程

| 题包文件名 | 源文件 | 内容 ID | 回合数 | 核心能力与内置反馈槽 |
| --- | --- | --- | --- | --- |
| `shapes_stars.kpg` | `curriculum/games/shapes_and_stars.lesson.json` | 20031 | 10 | 认识图形与听特征配对进阶（含 5 槽鼓励引导语） |
| `size_compare.kpg` | `curriculum/games/big_small_compare.lesson.json` | 20032 | 10 | 大小比较与三尺寸观察力（中性标签不剧透） |
| `count_plus.kpg` | `curriculum/games/counting_1_to_5_plus.lesson.json` | 20033 | 12 | 积木/圆点双向对应与节拍听音数数 |
| `animal_habits.kpg` | `curriculum/games/animal_friends_habits.lesson.json` | 20034 | 10 | 小动物朋友特征与生活习性问答（零模拟假叫声） |
| `block_tower.kpg` | `curriculum/games/block_tower_math.lesson.json` | 20035 | 10 | 积木高塔：5 以内多一个与少一个 |
| `good_habits.kpg` | `curriculum/games/daily_good_habits.lesson.json` | 20036 | 10 | 团团好习惯课堂：规律作息、清洁卫生与礼貌分享 |

### 新增 6 本原创团团中文绘本（KPB2 4 级灰度 & 1-bit 适配）

| 书名 | 源文件 | 内容 ID | 页数 | 结构与互动类型 |
| --- | --- | --- | --- | --- |
| 《团团的小菜园》 | `curriculum/stories/tuantuan/tuantuan_garden.story.json` | 1021 | 8 | 第二季 1/5 · 分支选路（种胡萝卜 / 种红苹果） |
| 《下雨天的音乐会》 | `curriculum/stories/tuantuan/tuantuan_rain.story.json` | 1022 | 7 | 第二季 2/5 · 2 道页内自然观察理解题 |
| 《团团去买菜》 | `curriculum/stories/tuantuan/tuantuan_market.story.json` | 1023 | 8 | 第二季 3/5 · 分支选摊位 + 果蔬点数与礼貌道谢 |
| 《勇敢的小团团》 | `curriculum/stories/tuantuan/tuantuan_doctor.story.json` | 1024 | 7 | 第二季 4/5 · 温和体检安抚故事 + 页内理解题 |
| 《轮流玩更开心》 | `curriculum/stories/tuantuan/tuantuan_share.story.json` | 1025 | 7 | 第二季 5/5 · 公园滑梯与跷跷板分享合作问答 |
| 《晚安小月亮》 | `curriculum/stories/tuantuan/tuantuan_moon.story.json` | 1026 | 6 | 独立轻柔睡前绘本（无题目、慢节奏停顿与轻呼噜，专供 B4 睡前仪式优先挑选） |

### 全量审核目录与一键验证命令

```sh
python -m tools.tuantuan_review_index --curriculum-catalog research_content/review_catalog
python -m tools.tuantuan_series pack-draft --output build/tuantuan-books
python -m tools.tuantuan_pilot_card --output-dir build/pilot-card
python -m tools.tuantuan_course_release --stage-dir review-pack --review-dir adult-reviews --output-dir releases --include-v10
```
