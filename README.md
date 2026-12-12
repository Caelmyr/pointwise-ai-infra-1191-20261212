# Cyclemark

Cyclemark 汇入边缘排序校正样本，用正权重拟合残差系数并发布到板端。编译、安装、请求准备和完结的记录都写进本地 SQLite，进程重开后仍能查到真正交付的值。

## 本地运行

使用 Python 3.11。以下命令从本目录运行，无需安装依赖。

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m cyclemark demo
PYTHONPATH=src python3 -m cyclemark bench --size 1000 --runs 5
PYTHONPATH=src python3 -m cyclemark fuzz --size 80 --turns 20 --seed 11
```

`demo` 摄入含重送的样本，编译并安装映像，在 fast 通道办理一次请求，最后使用新的数据库连接复查交付回执。默认用临时数据库，指定 `--database local.db` 可保留结果。

`bench` 记录本机转换吞吐、P95 和峰值内存。`fuzz` 重排、切块和重送同一组有效位置，核对拟合结果。完整操作见 [接口文档](docs/SPEC.md) 和 [设计](docs/DESIGN.md)。

## HTTP

```bash
PYTHONPATH=src python3 -m cyclemark --database local.db serve --port 24330
curl http://127.0.0.1:24330/healthz
curl http://127.0.0.1:24330/routes
```

使用 POST 调用业务操作，JSON 字段与 CLI 的 `action` 相同。示例材料在 `examples/calibration.json`。

## 容器

```bash
docker compose up --build
```
