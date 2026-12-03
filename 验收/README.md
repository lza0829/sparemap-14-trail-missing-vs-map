# 迁迹短窗导出 · 验收报告

- 题卡标签（逐字）：**`迁迹短窗导出`**
- 交付日期：2026-12-03（UTC）
- 应用：`备块楔/sparemap`（FastAPI + React18 + SQLite）
- 验收结论：**后端 pytest 15/15 通过；联调脚本 32/32 通过；进程重启复读 3/3 通过；UI 生产包控件对拍 77/77 通过。**

---

## 1. 截断时听谁：本卡的裁决

题卡给出两种互斥教义，并把两种错组合都定为**错账**，要求「一次只听一种」：

| 教义 | 主张 | 错账（题面明令禁止） |
|---|---|---|
| **听窗口完整**（`窗口完整`） | 窗口能核到本题关键迁写行（或约定窗内集合）即可认定迁写完整；窗外缺行不得否决已完成迁写，映射保持改后口径 | 窗口虽能作证，却因窗外缺行**把映射打回** |
| **听库内全量**（`全量必见`） | 窗口截断使关键行不可见时，**不得**报迁迹完整验收通过；必须先扩窗或换全量视图；映射虽已改，全行须可核或给出明确差异 | 窗口截断却仍按全库行数**报全量完整成功**（题面红线） |

**本次交付锁定唯一听法 = `全量必见`（听库内全量）。** 依据：

1. 题面红线逐字是「**短窗看不见关键行却报全量完整**」，正是 `全量必见` 的错账形态；题面规定的截断处置路径（观察判定 → 扩窗 → 满窗14甲对照）也只有在全量教义下才构成闭环。
2. 题面同时要求映射页逻辑号10「已经迁到新物理号」且不得被窗外缺行打回——因此 `全量必见` 只约束**迁迹完整性验收结论**，不回退映射、不阻断数据面新号读写：四格始终并排显示 `映射物理号=13`，扩窗核到关键行后新号读出/读回实测 `通过`。
3. `窗口完整` 没有被删去或伪装：它作为纯函数判定 `judge_verdict(..., mode="窗口完整")` 的另一分支完整实现（`PASS_WINDOW` / `WINDOW_KEY_MISSING`），并有切换演练测试证明系统能对拍两种账；但交付库的单行策略表 `export_policy(id=1)` 始终持久化为 `全量必见`，导出流程**只读取**该持久听法，请求体无法临时改听；切换测试在 `finally` 中还原。连续两次短窗导出、进程重启都不翻听。

> 关于题面「导出实现不写」：本次**未**另写 CSV/文件下载式导出器；「导出」落地为**窗口化导出审计面**（判定 + 三格 + 四格 + 纸面拓印 + 同屏联调 + 落库记录），证据以 JSON 与纸面 Markdown 分袋保存。

---

## 2. 冻结的验收数值（正库 `/workspace/data/sparemap.db`）

| 项 | 值 |
|---|---|
| 本题关键行 | `trail_events.id=5`，media_id=1，`迁写`，逻10，物10→**物13**，`at=2026-12-03T01:09:27Z` |
| 短窗 | 起 `2026-12-01T00:00:00Z` ～ 止 `2026-12-03T01:09:26Z`（**窗止 = 关键行时间戳 − 1 秒**，纯时间窗截断，未删任何行） |
| 记14 导出时库内行数 | **3**（#1 种子迁写 lba2 物2→物12 @2026-12-02；#4 标坏物10 @01:09:27；#5 关键行） |
| 记14 短窗可见行数 | **1**（仅 #1；#4/#5 时间戳均晚于窗止） |
| 记14 关键行是否落在窗外 | **是**；判定码 `SHORT_KEY_MISSING`，`passed=false`，结论含「不得报迁迹完整验收通过；必须先扩窗或换全量视图」 |
| 半截路径 | 逻11 半截写入 → 物14，`align=错位 / kind=落空`，落 #6 半截 @01:09:28、#7 擦除物11 @01:09:28；此后主卡库内共 5 行 |
| 满窗14甲 | 窗 `2000-01-01T00:00:00Z`～`2100-01-01T00:00:00Z`；库内 5 / 满窗可见 5；关键行 #5 可见=true；码 `PASS_FULL`，`passed=true`，结论含「迁迹完整通过」 |
| 半14 水位窗 | `[2026-12-02T00:00:00Z, 2026-12-02T12:34:43Z]`；两次重复均只见行 `[1]`、均 `SHORT_KEY_MISSING`，结果同回 |
| 倒置窗失败回退 | 起止倒置 → HTTP 400「导出窗口起止倒置，导出未写入（失败回退）」；校验先于写入，不产生导出记录残行 |
| 映射/读写 | 逻10 → 物13，generation=2，`对齐 / 在用`，payload `本题关键行-逻10`；读回 `verify=通过` |
| 副卡（media_id=2） | #2 标坏物3（软错0）、#3 迁写逻3 物3→物8（副卡关键字节）；旁读归一 sha256 前16位 `2b88e07c39093a6c`，主卡导出前后与 UI 旁读三处一致 |
| 听法持久化 | `export_policy` 仅 1 行：`mode=全量必见, tag=迁迹短窗导出, locked=1`；真实 uvicorn 杀进程重开后仍在 |

---

## 3. 题面条款 → 实现 / 对拍 / 证据 追溯矩阵

| 题面要求 | 代码/页面落点 | 对拍与证据 |
|---|---|---|
| 标签 `迁迹短窗导出` | `export_audit.CARD_TAG`、`export_policy.tag` 默认值；`Export.jsx` 页头标签；路由/导航「迁迹导出」 | `结果.json`/`ui-duichang-result.json` 的 `标签`；UI 断言「页头标签为迁迹短窗导出」 |
| 逻辑号10已迁新物理号、迁迹库多行 | `ensure_key_migration()` 幂等造关键迁写（标坏旧物10 + 真实 `write_lba`）；种子取备序使逻10 落物13 | 关键行 #5 拓印；`联调/映射物理号.json`；UI「①…#5 逻10 物10→物13」 |
| 短窗把关键行截在窗外 | 窗口过滤 `_within()`；收短控件按盘点 `建议短窗.end = 关键行−1s` 填窗 | `袋-记14/导出记14.json`、`短窗导出响应.json`；UI 断言窗止精确为 `01:09:26`、可见表仅 #1 |
| **一次只听一种** | 单行表 `export_policy id=1`；`build_export` 只读持久 mode；非法听法 400 | `tests/test_policy_and_helper.py`（单行计数=1、W→还原 F、非法 400）；UI 全程徽章断言 |
| 听窗口完整教义及其错账 | `judge_verdict()` 的 `MODE_WINDOW` 分支（`PASS_WINDOW`/`WINDOW_KEY_MISSING`） | `tests/test_verdict_doctrine.py` 两教义钉死；切换演练中 W+满窗→`PASS_WINDOW` 后还原 |
| 听库内全量教义及红线 | `MODE_FULL` 分支：`SHORT_KEY_MISSING/FULL_KEY_MISSING/FULL_DIFF/PASS_FULL` | 同文件红线参数化；UI「短窗结论不得出现完整通过」；runner 四格 `红线核对` |
| 短窗导出 | `POST /api/导出/窗口`（code 默认 `14`）；页面「④ 导出记14」 | `tests/test_card_q14_duichang.py` 主链；`run_acceptance.py phase_all`；UI 真实点击 2 次 |
| 扩窗后可见 | 「③ 扩窗至满窗」+「⑤ 满窗14甲」；code `14甲` | `袋-满窗14甲-扩窗对照/满窗14甲.json`（5/5、key visible、PASS_FULL）；UI 77 项中 ⑤ 全链断言 |
| **满窗14甲另袋 / 分袋** | 两个独立袋目录，请求 `bag` 字段分别指向两袋 | `袋-迁迹短窗导出-记14/` 与 `袋-满窗14甲-扩窗对照/` 物理分目录；UI 断言 14甲请求 bag 为满窗袋 |
| 半截导出失败回退 | 真实半截写入 `POST /读写/半截`（错位/落空）；窗口倒置在任何写入前 400 | `袋-记14/半截与失败回退.json`（含 400 详情与落库记录数 0）；pytest 坏时间窗/倒置用例 |
| 副卡迁迹不被主卡导出改写 | `GET /api/迁迹?media_id=2` 显式介质旁读；导出服务只写 media_id=1 | `袋-记14/副卡迁迹旁读-前.json`、`副卡迁迹旁读不变.json`（hash 前后相同）；UI 旁读 2 行且 hash 复算=`2b88e07c39093a6c` |
| 读写按所听按新号成功 | 数据面走真实映射 `read_lba/verify_readback`；同屏 `io-new-number` 面板 | `联调/读写新号.json`（读出 + 读回通过）；UI 点击两按钮断言 phys13/对齐/通过 |
| 核读投影与所听一致 | 每次导出向 `verify_proj` 追加 `kind=导出核读` 投影，措辞按 mode+code 生成（不闭环 vs 完整通过） | `联调/核读投影.json`；`tests/test_card_q14_duichang.py` 投影一致性；UI 断言投影表两类措辞齐备且与判定同向 |
| 迁迹导出/映射/读写/核读**同屏** | 单页 `frontend/src/pages/Export.jsx`：四格 + 记14三格 + 14甲 + 可见行 + 读写 + 核读投影 + 副卡 | `ui-export-rendered.html`（完整渲染 DOM 快照）；UI 末尾 9 个同屏锚点复检；静态契约测试 |
| 缺导出/扩窗控件**对拍先红** | 16 个稳定 `data-testid` 契约；`test_ui_contract.py` | 红基线 `证据/对拍-red-控件契约.log`（Export.jsx 缺失时 3 RED）；红 pytest `对拍-red-pytest.log`（5 failed/1 error）；绿 `对拍-green-full-2.log`（15 passed）；UI 77/77 |
| 导出前抄库行数入**导出记14** | `export_records.lib_count`（导出瞬间库计数）+ 三格 JSON | `导出记14.json`（lib_count=3）；`联调/库内直查计数.json`（sqlite 直查对拍） |
| 短窗可见数 + 结论支撑唯一教义 | 三格 `{短窗可见行数:1, 库内行数:3, 关键行是否落在窗外:是｜…}` | `联调/导出联调三格.json`（格一=1、格二=3、格三=满窗14甲关键行可见=true） |
| 导出旁证三件一致 | 库计数 / 短可见 / 验收结论同源于一次 `build_export` | `验收/结果.json` 32 checks；`联调/四格并排总核.json`（含红线核对字段） |
| 纸面拓印：窗起止 + 关键行时间戳原样 | `window_rubbing`、`key_rubbing`、`paper_last_cell` 落库并渲染 | 同袋 `导出记14-纸面.md`（与 JSON 同袋）；`满窗14甲-纸面.md`；UI 断言拓印串逐字 |
| 纸面最后一格抄关键行是否在窗外 | `cells[关键行是否落在窗外]` / `paper_last_cell` | 纸面末格「是｜…落在窗口 […] 之外」；重启复读仍为该三格 |
| 四格并排总核 | 响应 `四格` 键顺序固定：库内行数、短窗可见行数、映射物理号、验收结论；页面 `.audit-grid` 四格 | `联调/四格并排总核.json`；UI 逐格数值断言（1 / 3 或副本 5 / 13 / 码） |
| 红线：短窗看不见关键行却报全量完整 | 判定层 + 测试 + runner + UI 四重钉死；`SHORT_KEY_MISSING` 文案不含「完整通过」 | `test_verdict_doctrine.py` 红线参数化；UI「不得出现完整通过」；runner 红线核对 PASS |
| 连续两次短窗不翻听 | 策略单行只读；两次同参导出同码同计数，各追加投影但不改 policy | `袋-记14/连续两次短窗对照.json`；UI 连点两次断言码/mode/计数一致 |
| 水位导出**半14**同回 | code `半14` 落库；同水位重复导出 | `袋-记14/水位半14同回.json`（两次行 id 均 `[1]`、同码、`同回:true`） |
| 进程重开后**导出记14**仍可读 | 全部证据在 SQLite 持久表；重启只换进程不换库 | `tests/test_process_restart.py`（独立临时库真实 uvicorn 杀/启，全链 HTTP）；`联调/重启复读.json` + `结果-重启复读.json`（3/3） |
| 禁止删迁迹行冒充截断 | 截断仅靠窗口上界；无任何 DELETE trail 路径；验收后 7 行俱在 | 本报告 §2 行数链（3→5）与 `库内直查计数.json`；pytest 断言行数只增不减 |
| 页序：迁写→短窗导出→扩窗→映射→读写→核读 | 页面控件编号 ①～⑤ 与面板顺序；runner `phase_all` 按同一页序执行 | `run_acceptance.py` 检查序列；UI 脚本按同序点击并逐步断言 |
| 收口后再核记14三格不得缺 | runner 末段 + UI 导出后复检 + 重启后复读三重 | `结果.json` 末项 PASS；UI「导出收口后再核…三格不得缺」3 项 PASS；重启 3/3 |
| 精确令牌 `导出记14` / `满窗14甲` / `半14` | 记录 code、袋名、文件名、页面文案全部逐字使用 | 袋目录与文件名见 §4；API `/导出/记录/14`、`/导出/记录/14甲` |

---

## 4. 证据袋与文件索引

```
/workspace/验收/
├── README.md                         # 本报告
├── 结果.json                          # 联调脚本 phase_all：32 通过 / 0 失败
├── 结果-重启复读.json                  # phase_restart：3 通过 / 0 失败
├── 脚本/
│   └── run_acceptance.py              # 纯标准库联调器（HTTP 中文路由 + sqlite 直查 + 写全部证据）
├── 袋-迁迹短窗导出-记14/               # ★ 导出记14 与短窗导出纸面同袋
│   ├── 导出记14.json                  # 记14 全字段 + 三格 + 四格
│   ├── 导出记14-纸面.md               # 纸面拓印 + 最后一格（关键行在窗外=是）
│   ├── 短窗导出响应.json
│   ├── 连续两次短窗对照.json           # 两次短窗同码同计数（不翻听）
│   ├── 水位半14同回.json              # 半14 重复同回
│   ├── 半截与失败回退.json             # 半截错位/落空 + 倒置窗 400 零写入
│   ├── 副卡迁迹旁读-前.json
│   └── 副卡迁迹旁读不变.json           # sha256 前=后=2b88e07c39093a6c
├── 袋-满窗14甲-扩窗对照/               # ★ 满窗14甲 另袋/分袋
│   ├── 满窗14甲.json                  # 5/5、关键行可见、PASS_FULL
│   ├── 满窗14甲-纸面.md
│   └── 扩窗响应.json
├── 联调/
│   ├── 库内直查计数.json              # sqlite 只读直查，与 API 对拍
│   ├── 导出联调三格.json              # 格一=1（仅短窗可见）/ 格二=3（仅库内）/ 格三=true（14甲关键行可见）
│   ├── 映射物理号.json
│   ├── 读写新号.json                  # 读出 + 读回通过（物13）
│   ├── 核读投影.json
│   ├── 四格并排总核.json              # 库内行数/短窗可见/映射物理号/验收结论 + 红线核对
│   └── 重启复读.json
└── 证据/
    ├── 对拍-red-控件契约.log          # 先红：Export.jsx 缺失 → 3 RED
    ├── 对拍-red-pytest.log            # 先红基线：5 failed / 1 error
    ├── 对拍-green-backend-1/2/3.log   # 后端对拍逐步转绿
    ├── 对拍-green-full-1.log          # 首次全绿 15 passed
    ├── 对拍-green-full-2.log          # 最终复跑 15 passed（本报告同期）
    ├── frontend-build-1.log / -2.log  # 生产构建成功（产物哈希稳定 index-D56Z7hGi.js）
    ├── run-acceptance-all-1.log       # 32 PASS 控制台
    ├── run-acceptance-restart-1.log    # 重启复读 3 PASS
    ├── ui-duichang-run-1.log           # UI 对拍 harness 自测首跑（62 项中 55，失败均为脚本断言/同步问题，已修）
    ├── ui-duichang-run-2.log           # 修复后 77/77（12743 新鲜副本库）
    ├── ui-duichang-run-3-wrapper.log   # 一键脚本复跑 77/77（12744 自动起停）
    ├── ui-duichang-result.json         # ★ UI 77 项逐条结果 + 20 条真实网络请求留痕
    ├── ui-export-rendered.html        # 生产包渲染后的完整 DOM 快照（全面板有数据）
    ├── uvicorn-canonical-1/2-restart.log / uvicorn-ui-duichang*.log
```

代码与测试：

```
backend/app/services/export_audit.py   # 听法纯判定 + 窗口导出 + 拓印/三格/四格/投影 + 幂等造关键行
backend/app/routers/export.py          # /导出/听法 GET|POST、/导出/盘点、/导出/窗口、/导出/记录[/{code}]、/导出/造关键迁写
backend/app/db.py                      # export_policy / export_records 建表
backend/app/main.py                    # 挂载 export 路由
backend/app/services/remap.py、routers/trail.py  # list_trail 支持显式 media_id（副卡旁读）
frontend/src/pages/Export.jsx         # 同屏导出页（全部 data-testid 锚点）
frontend/src/App.jsx、vite.config.js、src/styles.css
tests/                                 # conftest + 5 个测试文件，15 用例
scripts/ui_duichang.mjs               # jsdom + dist 生产包控件对拍（77 断言）
scripts/run_ui_duichang.sh             # 一键：正库备份副本 → 起后端 → 77 项 → 关后端
pytest.ini
```

---

## 5. 红 → 绿 对拍记录（先红后绿）

1. **控件契约先红**：导出页尚未创建时运行 `tests/test_ui_contract.py`，`证据/对拍-red-控件契约.log` 记录 3 个 RED（文件不存在、锚点缺失、路由未注册）——满足「缺导出或扩窗控件对拍先红」。
2. **全量测试红基线**：`证据/对拍-red-pytest.log` 为实现落地前的 `5 failed, 1 error`（主链、重启、3 个契约用例红，教义测试因模块缺失 error）。
3. **转绿**：后端教义/主链/重启/策略/契约逐项实现后，`对拍-green-backend-1/2/3.log` 与 `对拍-green-full-1.log` 记录 `15 passed`；最终 `对拍-green-full-2.log` 复跑仍 `15 passed`。
4. **联调对拍**：纯标准库 `run_acceptance.py` 以中文路由真实 HTTP 调用 + sqlite 只读直查交叉验证，32/32；真实 uvicorn 杀进程重开后重启复读 3/3。
5. **运行时控件对拍**：`scripts/ui_duichang.mjs` 加载与 `npm run build` 同一哈希的生产包（`index-D56Z7hGi.js`，最终构建哈希不变）到 jsdom，用真实 `click()` 驱动全部控件并留痕 20 条请求；首跑暴露的 7 个差异经定位全部是**对拍脚本自身问题**（格值取到标题里的逻10、jsdom 省略零秒、JS 链式比较优先级、禁用按钮点击被吞的竞态），修复后 77/77；一键 wrapper 复跑同样 77/77。应用代码在这一轮未因 UI 对拍修改（构建产物前后哈希一致）。

> 环境备注：本容器是极简 Debian/WSL 镜像，无 root、无 `libatomic.so.1` 与 Chromium 全套系统库，Playwright 自带 node 与浏览器无法启动（已留诊断）；故运行时浏览器层采用 **jsdom 加载真实生产包 + 真实 React 事件链路 + 真实后端 HTTP**，配合静态契约测试与 HTTP 联调，覆盖控件存在性、点击接线、状态渲染与端到端判定。若在带桌面库的环境，可直接改用 Playwright 驱动同一 `Export.jsx`/dist 产物补截图。

---

## 6. 复现命令

```bash
# A. 后端测试（每个会话自动用全新临时库；含真实 uvicorn 子进程重启用例）
cd /workspace && /workspace/.venv/bin/python -m pytest tests/ -q
# 期望：15 passed

# B. 前端生产构建
cd /workspace/frontend && npm run build
# 期望：✓ built，dist/assets/index-D56Z7hGi.js

# C. 启动验收正库后端（12700）
cd /workspace/backend && \
  SPAREMAP_DB=/workspace/data/sparemap.db PYTHONPATH=/workspace/backend \
  /workspace/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 12700

# D. 联调 32 项（另开终端；会按题面页序跑全链并刷新 验收/ 下证据）
cd /workspace && /workspace/.venv/bin/python 验收/脚本/run_acceptance.py --phase all
# 重启复读（先手动杀掉 C 的服务并以同一命令重开，或用 pytest 的重启用例自动完成）
/workspace/.venv/bin/python 验收/脚本/run_acceptance.py --phase restart

# E. UI 控件对拍一键（自动备份正库到临时副本、起 12744、跑 77 项、自动关后端）
#     首次需 jsdom：cd /workspace/frontend && npm install --no-save jsdom
bash /workspace/scripts/run_ui_duichang.sh
# 期望：UI 控件对拍结果：77/77 通过，退出码 0
```

前端开发服务器（`npm run dev`，5173）与预览服务器（`npm run preview`，4173）均已在 `vite.config.js` 配置 `/api → http://127.0.0.1:12700` 代理；生产部署由 compose/nginx 承载 `dist` 并代理 `/api`。

---

## 7. 红线自检（逐条）

- [x] 短窗看不见关键行（#5 在 `01:09:27`，窗止 `01:09:26`）时，记14 码为 `SHORT_KEY_MISSING`、`passed=false`，任何产物/页面/投影均无「完整通过」字样。
- [x] 未用删除迁迹行制造截断：截断纯由窗口上界实现；关键行与全部 7 行在库可查。
- [x] 听法全局唯一且持久：`export_policy` 单行 `全量必见`；两次短窗、UI 全流程、进程重启均未翻听。
- [x] 没有因窗外缺行把映射打回：四格与所有响应映射物理号恒为 13；新号读出/读回通过。
- [x] 扩窗对照另袋分袋：`满窗14甲` 独立 code、独立袋目录，5/5 + `PASS_FULL` 闭环。
- [x] 副卡只读旁读，主卡导出前后 hash 不变（`2b88e07c39093a6c`）。
- [x] 失败回退：倒置窗 400 且零记录写入。
- [x] 记14 三格在导出收口后、UI 点击后、进程重开后三个时点复核均不缺。
- [x] 所有题面精确令牌（`导出记14`、`满窗14甲`、`半14`、`迁迹短窗导出`）与纸面最后一格要求均有逐字证据。
