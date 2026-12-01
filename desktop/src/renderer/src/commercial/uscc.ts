/**
 * 统一社会信用代码（USCC）前端预检——单一实现，注册页与企业空间读面共用。
 *
 * 规则照抄服务端单一真身 `server/src/fde_api/commercial/quota_service.py`
 * （`_USCC_CHARS` :45／`normalize_subject_key` :68——GB 32100-2015 31 字符，
 * 天然排除 I/O/S/V/Z）。前端只做同规则预检（长度 18 + 字符集）；校验位
 * mod-31 仍由后端判定（quota_service.py:82），前端不重复实现。
 */

const USCC_CHARS = "0123456789ABCDEFGHJKLMNPQRTUWXY"

/** 归一化与预检：返回 null=通过（同时给出归一化值），否则返回可读提示。 */
export function normalizeAndCheckUscc(raw: string): { key: string } | { problem: string } {
  const key = raw.trim().toUpperCase().replace(/[ -]/g, "")
  if (key.length !== 18) {
    return { problem: `统一社会信用代码须为 18 位（当前 ${key.length} 位）。` }
  }
  const illegal = [...key].filter((ch) => !USCC_CHARS.includes(ch))
  if (illegal.length > 0) {
    const unique = [...new Set(illegal)].join("、")
    return {
      problem:
        `统一社会信用代码含非法字符（${unique}）；该编码不含 I、O、S、V、Z，请核对后重新输入。`,
    }
  }
  return { key }
}
