# v9 独审补充：原始权限守卫入参

2026-12-03。沿用固定源 `64dedb2f442aed9d54b15da9877f34f38a256081`，依据 `src/auth/permissions.guard.ts`；这是源兼容修正，不改变正常 HTTP 身份模型。先记录映射，再修改 Python。原 HTTP/SDK 配方和封存证据不变。

| 原源码语义 | 已发现的 Python 差异 | 最小对应实现与验证 |
| --- | --- | --- |
| 第34行 `if (!user)` 在 required 非空时拒绝所有 JS falsy user | 仅拒绝 null/undefined；false、0、空字符串、NaN 后续抛 TypeError | 复用既有 `js_truthy`，返回原403；空对象和空数组仍为truthy，不提前403 |
| 第42行 `new Set(user.permissions ?? [])` 对字符串按迭代字符构造集合 | Python字符串成员测试把完整权限码当子串，错误放行 | 字符串转字符序列后执行精确成员比较；完整码拒绝、单字符命中、数组完整码保留 |

原70组直接 SDK guard输入未覆盖上述形状；新增测试标为源码推导验证，不冒称新原版运行证据。正常认证的 `AuthUser.permissions` 必为字符串数组，未发现这两差异可由正常 HTTP 用户对象触发。JWT → Roles → Permissions 顺序、ADMIN 权限旁路及无 required 直接通过保持。

实际修前12项测试为6 failed/6 passed；修后新增测试加现有SDK/HTTP边界共1900 passed（56.84秒）。两文件无缓存Ruff format/check和guards严格mypy通过；这仍是限定验证，完整suite另行执行。A独立复核新增12项及原70组guard，共82 passed；20文件及原197份证据核实，修前I1已关闭，当前C0/I0/M0。此句是审后状态更新，生产guard与被验证代码未变。
