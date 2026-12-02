# S3-MATCH-021 · 打分因子：候选企业的活跃度与对接响应率

会员空间平台匹配引擎的两个打分因子实现（工单 S3-MATCH-021，Python 3.11+）。

## 实现口径（与工单【本单范围】逐条对应）

### 活跃度（近 90 天）

三个子指标——小程序活跃天数、活动签到次数、有效互动次数——各自按**当前候选池的分位数归一化（P90 封顶）**后取平均：

```
normalized_i = min(metric_i / P90_pool(metric_i), 1.0)
activity = (normalized_days + normalized_checkins + normalized_interactions) / 3
```

P90 采用最近秩（nearest-rank）定义：取第 ⌈0.9 × n⌉ 小的原始值，不做插值，结果必为池内真实值，小池子下稳定。

### 响应率（近 180 天）

候选方收到的对接请求中 7 天内确认愿意洽谈的比例，贝叶斯平滑：

```
responsiveness = (accepted + 0.5 * 5) / (total + 5)
```

先验均值 0.5、先验强度 5（等价于 2.5 次伪确认 / 5 次伪请求）。**样本少于 3 次时响应率为 None**，证据文本固定显示「响应数据不足」，且不为响应率部分生成理由。

### 综合因子

```
factor = 0.6 * activity + 0.4 * responsiveness   （responsiveness 为 None 时 factor 为 None）
```

### 证据文本

全部由底层字段值生成，例如：

- 活跃：「近90天小程序活跃78天、活动签到12次、有效互动41次（来源：会员活跃日汇总、活动签到）」
- 响应：「近180天收到对接20次，7天内确认16次（来源：商机记录）」
- 样本不足：「响应数据不足」（不生成响应率理由）

## 目录结构

```
package/
  __init__.py            模块说明与口径总述
  data_adapter.py        读适配器接口（ActivityReader / ResponseReader）
  data_adapter_mock.py   确定性 mock 适配器（10 家虚构企业，覆盖全边界）
  factors.py             因子引擎（P90、归一化、贝叶斯平滑、证据文本）
tests/
  test_factors.py        33 个测试（对应 4 条验收标准 + 边界）
pytest.ini               pytest 配置
README.md                本文件
```

## 运行与测试

依赖：Python 3.11+、pytest（`pip install pytest`）。

```bash
# 运行全部测试
python -m pytest tests/ -v

# 快速示例：对 mock 池计算单家企业因子
python demo.py
```

预期测试结果：**33 passed**（在 Python 3.13.14 / pytest 9.2.0 实测通过；任何 3.11+ 均可运行）。

## 与其他工单的对接点（当前用 mock 先行）

| 适配器接口 | 对接工单 | 真实接入方式 |
|---|---|---|
| `ActivityReader.get_activity / pool_company_ids` | S3-TRK 会员日汇总接口 | 实现类替换为调用 S3-TRK API，返回 `ActivitySnapshot(active_days, checkin_count, interaction_count)` |
| `ResponseReader.get_response_records` | S2-CRM 商机/对接记录 | 实现类替换为调用 S2-CRM API，返回 180 天内 `ResponseRecord(request_id, responded_in_7d)` 列表 |

因子引擎只依赖上述接口（`package/factors.py` 顶部 import），替换实现零改动。

## 数据与保密

全部测试与 mock 数据为**虚构数据**（C-001~C-010 与 R-xxx 请求编号），不含任何真实个人或企业信息，不出现客户名称，无数据出境组件，无第三方 SDK 依赖（仅标准库 + pytest 测试框架）。
