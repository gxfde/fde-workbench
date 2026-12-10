"""线索受理层（漏斗-3 P1，2026-12-10）：官网表单 → 池。

``lead_intakes`` 是独立的**线索受理层**——不并入 ``projects``／
``user_registrations``／``lead_diagnostic_*`` 任一既有表（线索 ≠ 项目，
零外键指向 projects）。三路同收一个状态机（contact_form／registration／
diag_claim，P1 只落 contact_form）；USCC 去重只做受理层标记（同键不新开
行），**额度闸不在此复制**（一主体一份免费额度的闸在认领面 quota_service）。
零外发：只写库、只被运营读；不发信、不通知第三方、不变更外部状态。

口径权威＝docs/commercialization/线索受理与USCC去重口径-决策记录-重建版
-2026-12-05.md（三处待确认点 2026-12-10 蔡工「按推荐」拍板：P1 运营手动
导入 CLI 先行／运营呈现先 CLI 后桌面页／只做 USCC 去重）。
"""
