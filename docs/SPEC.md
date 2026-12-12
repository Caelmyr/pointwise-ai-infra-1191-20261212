# 接口与数据契约

CLI `python3 -m cyclemark --database local.db action NAME JSON` 和 HTTP `POST /api/NAME` 接受相同 JSON。CLI 的 JSON 可以写为 `-`，此时从标准输入读取。非正常业务状态包含错误或留置理由。

| 操作 | 参数和作用 |
| --- | --- |
| open | `run`、`policy.domain`，如 `{"axis":"2","side":"1"}`，运行的输入域建成后固定 |
| ingest | 一个包或 `{"blocks":[...]}`，上传同一运行的样本 |
| samples | `run`，可选 `source`、`after`、`limit`，按逻辑位置分页 |
| coverage | `run` 和可选 `maximum`，按逻辑流查看缺口及实际覆盖 |
| census | `run`，返回每个逻辑流的有效行数、量权及目标绝对峰值 |
| fit | `run`，可选 `block_size`，从当前样本快照读取训练报告 |
| compile | 同 fit，另把实际可执行的映像持久化 |
| images | `run` 和可选 `maximum`，显示归档映像及其样本代次 |
| compare | `first`、`second`，比较两份映像的数值域和周期 |
| qualification | `image`、`cycles`、`tolerance`，只读检查映像是否满足拟定限制 |
| image | `image`，读取存储的原始映像 |
| configure | `board`、`capability`，更新时给 `previous` 代；能力值 0–2 |
| board | `board`，当前活动映像和快线、复核周期 |
| install | `board`、`generation`、`image`，原子更新活动映像 |
| prepare | `board`、`ticket`、`request`，绑定进入时的活动映像 |
| complete | `ticket`，办理一次交付并存实际结果或明确留置 |
| receipts | `board` 与可选 `limit`、`after`，查看板端实际消费和票据 |
| read | `ticket`，只读持久化结果 |

采样包字段为 `run`、`producer`、`source`、`rows`。有可选 `mask`、`offset`、`stride`、`schema`。真实位置由 `offset + stride * slot` 计算。掩码为 false 时不读取所在槽，所有被掩码槽不占量权。已出现的真实位置仅在四个数值都相等时是重送。schema 1 使用 x、z、y、weight，schema 2 使用 axis、side、target、mass。量权省略时为 1。输入数值用整数或严格十进制字符串，输出精确值可能是分数字符串。

查询 `request` 有 `channel`、`x`、`z`、`tolerance`。`channel` 为 `fast` 或 `review`。准备操作本身不消耗计算周期。办理结果的 `cycles` 是实际消费，留置消费 0。不同 ticket 可重新受理；同一 ticket 的幂等重试沿用原交付，即使观测能力之后变化。持久化文件使用 WAL 并在事务内核验代次。
