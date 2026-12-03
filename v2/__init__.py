#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
榕盛商贸订单管理工作台 v3.4.4
（程序集名「订单管理工作台」，内部包名 v2 / 数据目录保持不动）

四域 + 订单枢纽：
  ① 招投标项目统计 —— 中标项目生成【一张内部订单】，由此产生排产数量
  ② 询配码项目 —— 独立域，明细数量为虚值，一个项目可产生【多张外部订单】
  ③ 订单管理 —— 外部/内部两类订单共用 qty_ordered 实值，是排产唯一数量来源
  ④ 生产排产 —— 挂订单明细；可挂中标项目作来源标签（不携带数量）

版本线（v3.4.3 起对外叫「榕盛商贸订单管理工作台」，程序集名「订单管理工作台」）：
  2.2 六视图三栏工作台 / 2.3 订单 17 列 / 2.4 订单排产 / 2.5 添加订单
  2.6 P0 数据安全 / 2.7 P1 工程化 / 2.8 P2 代码质量（拆分·方案·交期·CI）
  2.9 订单来源（招投标 / 北电电力 / 厦门龙净 / 京东平台 + 可手输）
  2.9.1 订单查询窗口收敛：六字段 + 关键字模糊，去顶部/底部说明文字
  2.9.2 订单编辑：双击/右键/动作清单进入，改头 + 改明细 + 增删行 + 删除整单，
        保存即落库并自动刷新；守恒与引用硬约束不变
  2.9.3 生产排产审批闭环：新建即开 Word 模板（已生成过直接复用）、导入审批文档、
        附件按订单归档（data/订单排产附件/<订单号>/）、附件 ≥2 类保存即默认已排产、
        整单排产（全部物资各建排产单并共用一张整单审批文档）
  2.9.4 下拉弹层主题修复：QComboBox 弹层 / 日历弹层写浅色 QSS + 应用装浅色调色板，
        深色系统下不再黑底选不中
  3.0   订单排产范围化：所有排产入口先开【订单排产】对话框，窗口内勾选物资决定
        分项 / 合并 / 整单（order_schedules.scope + batch_no），合并排产支持明细多选、
        多物资共用一张审批文档；整单排产不再直接弹 Word
  3.0.1 缺陷修复与应用图标：① APPROVAL_FILTER 尾逗号成元组致「导入生产排产审批」
        文件框打不开（setNameFilter 抛异常被 Qt 吞掉）——修正常量 + 过滤器归一 +
        pick_path/pick_paths 原生对话框兜底；② 订单物资勾选框自绘委托
        （品牌蓝底 + 白色对勾，深色系统下清晰可辨）；③ 新建询配码项目的
        「询配码文件路径」支持「浏览…」选文件；④ 应用图标（v2/ui/app.ico）
        贯通 exe / 任务栏 / 所有窗口标题栏；⑤ 全部弹窗版本徽标统一取
        v2/__init__.__version__（theme.BADGE），不再各自硬编码
  3.1   自动更新（方案 B 半自动）：启动 3 秒后后台拉 manifest.json 比对版本
        （file / UNC / HTTP 均可，帮助 → 设置更新源… 配置），有新版弹窗展示
        更新说明 → 一键「立即更新」= 下载 zip（SHA256 校验）→ 解压到
        _update_staging → 新版 exe --apply-update 作为更新器执行目录交换
        （data/ 原位保留、旧目录进 _old_ 备份、失败自动回滚）→ 自动重启新版；
        发布侧 tools/release.py 一条命令出 zip + SHA256 + manifest.json
  3.1.1 云盘文件读取修复：Windows 文件框改资源管理器原生对话框（OneDrive
        Shell 集成）+ 侧边栏补云盘根目录；新增 core/cloudfile.py 处理按需同步
        「仅联机」占位文件（RECALL_ON_DATA_ACCESS / OFFLINE），守护线程水合到
        本地缓存副本 + 超时/大小校验 + UI 事件刷新，docread / excelio /
        订单排产附件 / 更新清单全部接入；离线时给「始终保留在此设备上」明确提示
  3.1.2 订单排产动作收敛（用户第 11 轮）：删除「导入图片」「导入图纸」两个按钮，
        只留「导入生产排产审批」一个入口且可一次导入任意类型文件（classify_file
        按扩展名自动归类：审批/图片/图纸/其他）；★ 已排产口径改为「至少存在 1 个
        Word/Excel 格式审批文件」，图片/图纸/PDF/其它只登记不触发，「保存时排满」
        勾选项默认关闭以免绕过判定；「新建生产排产审批」只生成并登记 .docx 模板，
        不再自动启动本机 Word（保留服务层 open_approval 供外部脚本兼容）
  3.2.0 界面升级（用户第 12 轮）：① 新增 ui/datefield.py 统一 DatePicker
        （只读输入框 + 弹出 QCalendarWidget 日历，支持今天/清空），FormDialog
        type=date / 查询窗口起止日期 / 审计日志时间范围 / 新建与编辑订单的
        交货日期·下单日期全部接入，禁止手工输入且 text/setText/clear 接口兼容；
        ② 操作导航每个分组标题带 ▼/→ 指示器，可单独折叠，支持全部展开/折叠，
        搜索命中自动展开；③ 整个导航可隐藏，左侧留 30px 恢复条，
        「视图 → 显示操作导航」(Ctrl+Shift+N) 同步勾选，折叠/隐藏状态写入
        data/ui_state.json（core/uistate.py，更新器交换目录时 data/ 原位保留）；
        ④ ACTION_GROUPS 名称去编号/星号/口语括号改为短正式名，完整口径放
        第 4 元素 tooltip，菜单措辞同源；⑤ 右侧结果区按视图动态生成快捷操作栏
        （PRIMARY_ACTIONS 单一数据源）+「更多操作」完整菜单，与导航/菜单共用
        _run_action 执行口。无 schema 变更（仍 v6）
  3.3.0 临期订单自动通知（用户第 13 轮）：距交货期 ≤10 天自动提醒，
        状态改为「已发货」后不再提醒。① models 新增正式状态 SHIPPED=已发货
        + NO_REMIND 单一终态集合（含历史「发货中/已交付/已验收/关闭/作废」），
        状态机补发货流转边，导入归一「已发货」直接落 SHIPPED，交期表口径同源；
        ② 新增 core/duereminder.py（日期容错 / 10 天窗口 / 逾期照催 /
        长期逾期分栏 / 清单指纹 / mark_shipped 状态机+审计）与
        core/reminder_prefs.py（data/reminder.json：启用·提前天数·逾期上限·
        弹窗·托盘·当日去重与稍后提醒）；③ ui/due_dialog.py 清单与设置弹窗，
        panels/due_actions.py 独立 Mixin 挂状态栏常驻徽标、启动 2.5s 弹窗、
        Windows 托盘气泡、每小时复查、动作后即时刷新；④ 导航「临期订单 /
        标记已发货 / 交期提醒设置」+ 菜单「提醒(&R)」+ 清单里一键发货。
        无 schema 变更（仍 v6），data/ 原位保留

  3.4.0 订单排产文件 + 采购合同管理（用户第 14 轮）：① 订单主表右键新增
        「排产文件」，新增 ui/schedule_files_dialog.py 一屏查看该单全部排产单与
        随单附件（按物理路径去重），支持打开本机程序编辑内容、重命名、替换内容、
        更改类别、移除、导入、编辑排产单备注/数量/审批状态；服务层写操作按
        file_path 同步整组兄弟登记，合并 / 整单共用文件不留死链；
        ② 生产排产操作模块新增「采购合同管理」：新增 domains/contract.py
        服务层 + ui/contract_dialog.py 管理窗口 + panels/contract_actions.py，
        完成合同生成（按订单明细出 Word 采购合同）、导入（任意格式自动分类）、
        编辑、状态流转、附件管理、台账导出与删除；③ schema.sql 追加
        purchase_contracts / purchase_contract_files 两张 IF NOT EXISTS 表，
        老库启动自动补建，schema_meta 仍 v6、CURRENT_SCHEMA_VERSION 不变，
        真实库零迁移零改动；④ 导航 / 菜单 / 主界面快捷栏三处同源接入。
        无 schema 版本变更（仍 v6），data/ 原位保留
  3.4.1 合同-订单联动（用户第 15 轮）：① 采购合同管理的订单下拉（筛选区 +
        台账表单）显示「订单项目编号（需方单位）」，项目编号为空回退系统单号；
        ② 订单主表在「汇总口径」前新增「采购合同编号」列，只统计签订后的
        合同（已签订/执行中/已完成，SIGNED_STATUSES），多个用「、」连接，
        单击该列直接打开该订单的采购合同管理窗口并定位到已签订合同；
        ③ 订单管理页面移除「系统单号」列（15 → 16 列重排，需方单位为宽列）。
        无 schema 变更（仍 v6），data/ 原位保留
  3.4.2 客户名称统一 + 智能输入（用户第 16 轮）：① 全系统字段展示口径统一为
        「客户名称」（订单/招投标/询配码表头、查询面板、交期提醒、导入向导表头、
        排产单与审批单 Word 模板、维护域），历史 Excel/文档里的「需方单位」「客户」
        仍作别名兼容；数据库列名 customer 不动，零迁移；
        ② 新增 ui/customerfield.py：collect_customer_names() 从 orders 为主、
        bid_projects/code_projects 补充去重汇总历史客户（按频次排序），
        CustomerComboBox 可编辑下拉 + 包含匹配补全，输入关键字即时筛选、
        也可直接手输新客户，兼容 text()/setText()；
        ③ 新建询配码项目 / 新建招投标项目 / 新建订单 / 编辑订单四处全部接入，
        FormDialog 新增 type=customer 统一支撑前两处。
  3.4.3 品牌更名（用户第 17 轮）：① 界面显示名「产品全链路管理工作台」→
        「榕盛商贸订单管理工作台」（窗口标题 / 品牌栏 / 关于 / 托盘 / Word 页脚 /
        应用名 / 单实例提示 / 校验与发布脚本文案），全系统以本文件 APP_TITLE
        单一数据源为准；② 打包产物（dist 目录 / 主 exe / 更新 zip）统一为
        「订单管理工作台」，exe 版本资源写入公司「榕盛商贸」与产品名；
        ③ 更新链路兼容：新包内保留 ProductSuite_v2.2.exe 兼容别名，
        updater 增加 find_main_exe() 智能发现与 marker.launch_exe，
        旧版升级时既能被旧更新器定位，升级后又自动拉起中文名主 exe。
        无 schema 变更（仍 v6），data/ 原位保留。

  3.4.4 更新链路修复（用户第 19 轮）：① 修复「更新包里找不到主程序」——
        _update_staging 残留旧解压目录时旧版 unpack_zip 会返回暂存根，
        现由 prepare_update 解压前清空暂存区 + unpack_zip 按「含主 exe」
        智能挑选（取最新目录）；② 修复历史 WinError 5 ——更新器进程自身
        占用 staging/_internal DLL，移动该目录被 Windows 拒绝，改为
        copytree 复制到 target，staging 留待下次清理；
        ③ 失败回滚先清半成品 target 再还原旧目录；④ 旧下载 zip 只留最近 2 个。
        无 schema 变更（仍 v6），data/ 原位保留。

  3.4.5 采购合同「导入即签订」+ 往来单位智能输入（用户第 20 轮）：
        ① 导入合同文件时，取文件名【第一个中文字符之前】的 ASCII 段作合同编号
          （尾部 -- / _ / 空白自动清理），以文件名（不含扩展名）作合同名称，
          台账状态自动流转为「已签订」；只有「新建合同」表单初始状态才是「草稿」；
        ② 新增 domains/contract.py 的 doc_no_from_filename /
          contract_name_from_filename / mark_signed / rename_doc_no /
          import_contract_files：按编号分组归档、编号已存在直接复用、
          草稿台账升格时同步迁移目录与 file_path、执行中/已完成不回退状态；
          生产排产快捷入口与合同管理窗口「导入合同」两条链路同源；
        ③ 新增 ui/partyfield.py：collect_party_names 从历史采购合同收集
          需方(buyer) / 供方(supplier)（需方另补 orders.customer），
          PartyComboBox 复用 v3.4.2 客户名称智能输入契约（关键字包含匹配 +
          自由新输）；FormDialog 新增 type=party，合同表单供方 / 需方接入。
        零迁移：不建字典表、schema_meta 仍 v6，data/ 原位保留。

  3.4.6 采购合同金额取自合同文档（用户第 21 轮）：
        ① 新增 core/contract_amount.py：把 docx/doc/xlsx/xls/csv/txt/pdf/图片
          统一降成「行文本」，按明确总金额标签 / 中文大写金额 / 合计行取总金额；
          「不含税金额、增值税金额、单价、合同额20%」等干扰项连同其数字硬排除；
          旧版二进制 .doc 不依赖 Office，OLE 正文 UTF-16LE 扫描即可读取，
          Word COM 仅作解析不到时的增强通道；只读、零副作用、永不抛异常；
        ② domains/contract.py 的 import_contract_files 不再写订单 amount_total：
          先建 0 再按分组文档命中写金额；识别不到留空并提示人工补录；
          用户手工填过的金额不覆盖；历史被订单总额顶替的自动金额会被纠正；
        ③ 新增 refresh_amount_from_files() 与合同管理窗口「重读金额」按钮，
          对已归档文件重算金额；两条导入入口的结果栏显示金额来源摘要。
        零迁移：schema_meta 仍 v6，data/ 原位保留。

  3.5.0 订单盈亏与多供应商采购归集（用户第 22 轮，三条口径拍板）：
        ① schema_meta 升至 v7：新增 purchase_contract_items 桥表
          （合同 ↔ 订单明细，多对多），purchase_contracts 补 tax_included /
          amount_source；老库 v7 迁移只对「唯一明细 + 已签 + 金额>0」的历史
          合同安全回填，多明细无合同的订单不猜不摊，既有业务数据零改动；
        ② 新增 domains/profit.py（口径唯一来源）：销售额 = Σ 订单明细
          （与表头差额告警）、采购额 = Σ 已签合同分配明细（统一含税）、
          未覆盖物资标「不完整」、含税混用时利润率不出数；金额走 Decimal；
        ③ 合同管理窗口新增「物资分配」页：一张订单多项物资可分签不同供应商，
          一份合同也可跨多张订单；数量守恒硬校验；Word 合同模板改为只输出
          本合同分配明细 + 含税采购单价（修掉销售价当采购价的旧错）；
        ④ 订单页新增采购合计 / 毛利 / 利润率 / 覆盖度四列；
          新增「经营分析」窗口：分组柱（销售 / 采购 / 毛利）+ 利润率折线
          （次轴），可按订单 / 供应商 / 月份切换，导出 PNG 与 Excel 三张账面表；
          图表用 Qt 原生 QPainter 自绘，零新增依赖、冻结包零风险。
        「生成采购合同」快捷入口不再抢该订单第一份合同，只复用最新草稿。

  3.5.3 两段式建单（对齐询配码项目范式）：新建订单只建订单头，明细不再必填；
        选中订单后用「录入订单明细」（9 字段表格一次存多行）或「导入订单明细」
        （CSV / Excel，只认 9 列明细、不分组不建单头、表头可自动定位）补录；
        两个动作与「新增订单」同处导航 / 菜单 / 快捷栏，订单主表右键亦可直达。
        旧「导入订单」17 列整单模板保持原行为；schema 仍 v7、零 DDL 改动。

  3.5.4 源代码上 GitHub + 自动更新改走 GitHub Releases：
        更新源新增 github:owner/repo[@tag] 形态，读最新 Release 的
        manifest.json 资产直链（公开仓库匿名可读、零 API 配额、无需 token），
        清单里的 zip 是同 Release 资产绝对 URL；下载带 UA + 60 秒读超时，
        中断删半截包，SHA256 仍为最终防线。旧本地发布目录源自动切到 GitHub
        并留作离线备用源（check() 主源失败自动回退），本机/UNC/HTTP 源全兼容。
        发布侧新增 tools/publish_github.py：校验 SHA256 → 生成 GitHub 版清单 →
        创建/复用 Release → 上传 zip + manifest.json → 回读资产与直链核对。
        顺手修复「首次设置更新源」作用域缺 updater 导入的 NameError。
        主站不可达时自动改走 api.github.com 资产端点，代理异常自动直连重试。
        schema 仍 v7、零 DDL 改动，data/ 原位保留。

  3.5.5 投标明细导入模板对齐真实业务表样（2026-12-02）：
        改为 15 列（序号 / 物资名称 / 规格型号 / 单位 / 数量 / 含税单价 /
        合计 / 技术要求 / 品牌厂家 / 备注 / 含税报价 / 合计 / 对外报价 /
        报价系数 / 采购预算）。源表 G1 与 L1 都叫「合计」、J1 表头含换行、
        表头不粗体不填色、G/M 是公式、K/L 是空占位，旧 8 列固定表头映射
        整表判失败。新增 core/bid_fields.py 单一来源：按【列序号】定位表头
        并映射，前 12 行自动找表头，重复列名 / 公式列 / 图片锚点空行全跳过；
        采购预算 → purchase_price、报价系数 → quote_ratio，对外报价仍由
        purchase_price ÷ quote_ratio 重算；旧 8 列模板与 map_template_rows()
        旧签名继续可用。UI 新增 ImportBidItemsDialog（预览 + 逐行诊断报告）。
        schema 仍 v7、零 DDL 改动。

  3.5.6 操作导航命名与顺序对齐（2026-12-02）：
        「询报价与招投标」分组、业务子菜单、视图徽标、查询菜单、查询面板
        视图名、窗口标题与品牌副标题统一改称「招投标项目」；左侧导航、
        业务菜单、右侧快捷栏三处同序：新增招标项目 → 导入投标明细 →
        编辑记录。招投标分组内的编辑记录 view=None（作用于当前点选行），
        第 ⑥ 分组「单据维护」的全局入口保留，其它视图照常可用。
        新增 test_nav_bid_v356.py 18 项回归。schema 仍 v7、零 DDL 改动。

  3.5.7 新建招投标项目一窗式 + 编辑入口改名（2026-12-02）：
        新增 ui/bid_project_dialog.py：项目头 6 字段 + 9 列可编辑明细表，
        手工录入与「导入投标明细…」在同一窗口完成；文件解析复用
        core/excelio.parse_bid_item_file()（15 列真实表样 / 旧 8 列模板通吃），
        不另写列名映射，逐行诊断与表头行号在窗口内可见。
        _new_bid() 收集 result_spec() 后一次 create_project + 逐行 add_item，
        单行坏数据不毁掉项目头；独立「导入投标明细」入口保留供事后补录。
        招投标分组第三项「编辑记录」改名「编辑招投标」，全局「单据维护」组
        仍叫「编辑记录」；find_action() 增加通用条目回落，避免其它视图
        带出招投标域名标签。新增 test_bid_project_dialog_v357.py 专项回归。
        schema 仍 v7、零 DDL 改动。

  3.5.8 三个新建窗口统一一窗式（2026-12-03）：
        「新增询配码项目」「新增订单」的操作逻辑对齐「新增招标项目」——
        头字段 + 明细表格（添加 / 编辑 / 删除 / 清空）+「导入…」+「下载导入模板」
        全部收在同一个窗口，点一次保存把头与明细一并落库。
        新增 ui/code_project_dialog.py（6 字段头 + 10 列明细，复用
        parse_code_item_file()）、ui/one_window_items.py（三窗口共用的数值格式化、
        文件过滤与导入报告口径）；dialogs.NewOrderDialog 明细区改为默认展开并
        接入 parse_order_item_file()，一次 create_from_spec() 单事务落库。
        _new_code() 用 add_items_bulk() 优先、失败时逐行保存以保住项目头；
        独立「录入 / 导入明细」动作全部保留，用于已建单据补录。
        新增 test_one_window_v358.py 专项回归。schema 仍 v7、零 DDL 改动。

  3.5.9 询配码补录入口顺序对齐（2026-12-03）：
        ACTION_GROUPS["codes"] 前三项改为「新增询配码项目 → 导入配码明细 →
        录入询配码明细」，与招投标组「新增 → 导入 → 编辑」的排布一致；
        其余 4 项保持原相对顺序，PRIMARY_ACTIONS["codes"] 前三项同序且去重。
        业务子菜单不再手写清单，改为遍历 ACTION_GROUPS[1]，导航 / 菜单 /
        快捷栏 / 更多操作四处同源（主窗口 894 行，守住 <900 护栏）。
        新增 test_nav_codes_v359.py 13 项专项回归。schema 仍 v7、零 DDL 改动。

  3.5.10 招投标 / 询配码项目新增「项目来源」（2026-12-03）：
        两个新建窗口的项目头由 6 字段扩到 7 字段，新增「项目来源」输入——
        可编辑下拉（预设四值 + 历史候选自动累积 + 关键字包含匹配），
        也可直接手输任意新来源，按原文落库。
        新增 core/project_sources.py（候选口径单一来源）与
        ui/projectsourcefield.py（ProjectSourceComboBox）；
        bid_projects / code_projects 各补一列 project_source，
        走 SCHEMA_ADDITIONS 幂等补列，schema_meta 仍 v7、历史项目留空。
        服务层两个 create_project 接收该字段；「编辑记录 / 编辑招投标」
        可改，主结果表新增「项目来源」列并纳入模糊检索，导出 SELECT * 自动带出。
        新增 test_project_source_v3510.py 专项回归。

设计文档：docs/系统框架设计_v2.2.md
"""
__version__ = "3.5.10"

# ── 品牌与程序集名称（v3.4.3 单一数据源）────────────────────
# UI、Word 模板、打包脚本、发布脚本、更新器一律引用这里的常量，禁止再写死字面量。
APP_TITLE = "榕盛商贸订单管理工作台"        # 窗口 / 托盘 / 文档展示名
ASSEMBLY_NAME = "订单管理工作台"            # dist 目录 / exe 主名 / 更新 zip 主名
EXE_NAME = f"{ASSEMBLY_NAME}.exe"          # 正式主程序
LEGACY_EXE_NAME = "ProductSuite_v2.2.exe"  # 兼容旧版更新器与既有桌面快捷方式
