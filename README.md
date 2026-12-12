# Cyclemark

Cyclemark 汇入边缘排序校正样本，用正权重在同一批证据上拟合单轴与双路联合残差，并把可执行映像发布到板端。编译、安装、请求准备和完结的记录都写进本地 SQLite，进程重开后仍能查到真正交付的值。

## 本地运行

使用 Python 3.11。以下命令从本目录运行，无需安装依赖。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m cyclemark demo
PYTHONPATH=src python3 -m cyclemark bench --size 1000 --runs 5
PYTHONPATH=src python3 -m cyclemark fuzz --size 80 --turns 20 --seed 11
python3 scripts/scenario.py
```

`demo` 摄入含尾部切分、掩码槽和乱序重送的样本，输出双模型报告，分别编译单轴与联合映像，在 fast 通道交付单轴结果、在 review 通道交付联合结果，最后用新的数据库连接复查两条回执与账目。

`scripts/scenario.py` 是端到端的可复跑验证：它核对 `7/3`、`(2,1)`、`5/3` 与 `0` 证书，验证降预算后重开进程不消费周期、旧回执仍可读、退化联合数据被显式标出且拒绝签发联合映像。传入 `--database PATH` 可保留现场。

`bench` 记录本机转换吞吐、P95 和峰值内存。`fuzz` 重排、切块和重送同一组有效位置，核对拟合结果。完整操作见 [接口文档](docs/SPEC.md) 和 [设计](docs/DESIGN.md)。

## HTTP

```bash
PYTHONPATH=src python3 -m cyclemark --database local.db serve --port 24330
curl http://127.0.0.1:24330/healthz
curl http://127.0.0.1:24330/routes
```

使用 POST 调用业务操作，JSON 字段与 CLI 的 `action` 相同，二者共享同一业务逻辑。示例材料在 `examples/calibration.json`。

## 容器

```bash
docker compose up --build
```
