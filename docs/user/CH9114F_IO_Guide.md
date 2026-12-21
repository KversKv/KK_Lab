# I/O 使用教程（CH9114F）

> 适用对象：拿到 `ch9114f.py` 驱动包，希望通过 Python 控制 CH9114F GPIO 的使用者。
> 本文只讲使用方法，不涉及内部实现。

**附件下载：**

（此处留空，待补充附件链接）

---

## 1. 环境准备

1. **安装串口驱动**：目标电脑运行附件中 `CH343SER/Driver/SETUP.EXE`（或 `DRVSETUP64/DRVSETUP64.exe`），安装完成后插入设备，设备管理器应出现 4 个 CH343 串口（COMx）。
2. **Python 环境**：Python 3.8+，安装依赖：

   ```powershell
   pip install pyserial
   ```

3. **DLL 位数对应**：64 位 Python 加载 `CH343PTA64.DLL`，32 位 Python 加载 `CH343PT.DLL`，驱动自动选择，无需手动配置。

## 2. 文件放置（重要）

DLL 按相对路径查找，**必须保持以下目录结构**：

```text
你的工作目录/
├── ch9114f.py
└── CH343SER/
    └── Driver/
        ├── CH343PTA64.DLL
        └── CH343PT.DLL
```

脚本与 `ch9114f.py` 放在同一目录即可直接 `import`。

## 3. 快速上手

```python
from ch9114f import CH9114F, HIGH, LOW

io = CH9114F(port="auto")   # auto = 自动选择设备的最后一个 UART 口
io.connect()                # 连接成功返回 True

io.set_output(0)            # GPIO0 设为输出
io.high(0)                  # 输出高电平
print(io.read(0))           # 读回 1
io.low(0)                   # 输出低电平
io.hiz(0)                   # 释放为高阻态

io.disconnect()             # 用完断开
```

推荐用 `with`，自动连接 / 自动断开，批量操作放在同一个会话里：

```python
from ch9114f import CH9114F, HIGH, LOW

with CH9114F() as io:
    io.setGPIO2(HIGH)       # GPIO2 输出高
    io.setGPIO3(LOW)        # GPIO3 输出低
    print(io.getGPIO2())    # 读回 GPIO2
```

指定端口：`CH9114F(port="COM12")`。

## 4. 输出控制

| 方法 | 说明 |
|---|---|
| `set_output(pin)` | 将引脚配置为 GPIO 输出（写电平前会自动调用，一般无需手动调） |
| `high(pin)` | 输出高电平 |
| `low(pin)` | 输出低电平 |
| `out(pin, value)` | 输出指定电平，value：1=高，0=低 |
| `set_gpio(pin, level)` | 一步完成"置输出 + 写电平"，未连接时自动临时连接 |
| `setGPIO0(level)` ~ `setGPIO31(level)` | 每个引脚的快捷方法，默认 level=HIGH |

```python
with CH9114F() as io:
    io.high(5)              # GPIO5 = 高
    io.out(6, 0)            # GPIO6 = 低
    io.set_gpio(7, HIGH)    # GPIO7 = 高（自动确保输出方向）
    io.setGPIO8(LOW)        # GPIO8 = 低
```

## 5. 输入读取

| 方法 | 说明 |
|---|---|
| `set_input(pin)` | 将引脚配置为 GPIO 输入 |
| `read(pin)` | 读单脚电平，返回 0 / 1 |
| `read_input(pin)` | 一步完成"置输入 + 读取"，自动会话 |
| `get_gpio(pin)` | 读单脚电平，自动会话 |
| `getGPIO0()` ~ `getGPIO31()` | 每个引脚的快捷读取方法 |
| `read_all()` | 一次读回全部引脚状态（32 位整数，bit N 对应 GPIO N） |

```python
with CH9114F() as io:
    io.set_input(4)
    print(io.read(4))           # 0 或 1

    print(io.read_input(4))     # 等价写法，自动置输入
    print(io.getGPIO4())        # 快捷读法

    status = io.read_all()      # 全部引脚
    print((status >> 4) & 1)    # 从整型状态中取 GPIO4
```

## 6. 电平翻转

| 方法 | 说明 |
|---|---|
| `toggle(pin)` | 读当前电平后翻转（需已连接） |
| `toggle_gpio(pin)` | 同上，自动会话，返回翻转后的电平 |
| `toggleGPIO0()` ~ `toggleGPIO31()` | 每脚快捷方法 |

```python
with CH9114F() as io:
    io.set_gpio(1, HIGH)
    print(io.toggle_gpio(1))    # 1 -> 0，返回 0
    print(io.toggleGPIO1())     # 0 -> 1，返回 1
```

## 7. 脉冲输出

```python
pulse(pin, width_ms=10, active=1, release_high_z=True)
```

| 参数 | 说明 |
|---|---|
| `pin` | 引脚号 |
| `width_ms` | 有效电平持续宽度（毫秒） |
| `active` | 有效电平：1=高脉冲，0=低脉冲 |
| `release_high_z` | 脉冲结束后是否释放为高阻态，默认 True |

时序：空闲电平 → 有效电平 → 保持 width_ms → 回到空闲电平 →（可选）释放高阻。

```python
with CH9114F() as io:
    io.pulse(5, width_ms=10)                 # GPIO5 输出 10ms 高脉冲，结束释放高阻
    io.pulse(6, width_ms=50, active=0)       # GPIO6 输出 50ms 低脉冲
    io.pulse(7, width_ms=5, release_high_z=False)  # 结束后保持输出方向
```

注意：脉宽由软件延时实现，毫秒级精度有限，不适用于严格时序场合。

## 8. 释放引脚（高阻态）

| 方法 | 说明 |
|---|---|
| `hiz(pin)` | 释放引脚为高阻浮空输入，去掉输出驱动 |
| `in_pull(pin, pull)` | CH9114F 无上下拉能力，任意 pull 参数均按浮空输入处理（等同 hiz） |

```python
with CH9114F() as io:
    io.high(3)
    io.hiz(3)               # 用完释放，不再驱动外部电路
```

**注意**：需要上拉 / 下拉的电路请在外部配电阻，不要依赖芯片内部上下拉。

## 9. 读回引脚配置

```python
get_config(pin)   # 返回 dict
```

```python
with CH9114F() as io:
    io.set_gpio(2, HIGH)
    cfg = io.get_config(2)
    print(cfg)
    # {'gpio_func': True, 'direction': 1, 'level': 1}
    # gpio_func: True=GPIO 功能  direction: 1=输出/0=输入  level: 当前电平
```

## 10. 多引脚批量操作（掩码）

掩码规则：**bit N 对应 GPIO N**（bit0=GPIO0，bit1=GPIO1 …）。一次调用同时操作多个引脚。

| 方法 | 说明 |
|---|---|
| `config_mask(enable, func, dir_out)` | 批量配置：enable=改哪些脚，func=1 为 GPIO 功能，dir_out=1 为输出 |
| `set_mask(enable, data_out)` | 批量写电平：enable=改哪些脚，data_out=对应电平 |

```python
with CH9114F() as io:
    # 把 GPIO2、GPIO3 同时设为 GPIO 输出：bit2|bit3 = 0b1100
    io.config_mask(0b1100, 0b1100, 0b1100)
    # GPIO2 拉低、GPIO3 拉高，一次下发
    io.set_mask(0b1100, 0b1000)
```

## 11. 端口查找

```python
from ch9114f import list_ch9114f_ports, find_ch9114f_port, find_ch9114f_last_port

print(list_ch9114f_ports())        # 所有 CH9114F 串口，按 UART 顺序排列
print(find_ch9114f_port())         # 第一个 UART 口（或 None）
print(find_ch9114f_last_port())    # 最后一个 UART 口（GPIO 控制口，auto 即选它）
```

多台设备同时插入时，用 `CH9114F(port="COMx")` 显式指定，避免 auto 选错。

## 12. 其他实用方法

| 方法 | 说明 |
|---|---|
| `is_connected()` | 是否已连接 |
| `identify()` | 返回芯片型号 / 固件版本 / 引脚数描述字符串 |
| `gpio_count` | 属性，芯片实际上报的 GPIO 数量 |
| `close()` | 等同 disconnect |

## 13. 注意事项汇总

1. **引脚范围**：接口接受 0~31，CH9114F 实际 16 路（GPIO0~GPIO15），以 `gpio_count` 为准；越界抛异常。
2. **改方向前先确认电路**：把外部正在驱动的引脚改为输出可能造成短路损坏芯片。
3. **高阻必须用 `hiz()`**：不要用其他方式"释放"引脚，否则引脚可能仍处于驱动状态。
4. **无内部上下拉**：`in_pull` 的 up/down 对本芯片无效，等同浮空输入。
5. **频繁操作请保持连接**：`set_gpio / get_gpio / toggle_gpio` 在未连接时会临时连接、用完即断；批量操作请先 `connect()` 或使用 `with`，避免反复开关端口。
6. **连接失败排查**：确认串口驱动已装、设备管理器能看到 COM 口、DLL 目录结构正确、Python 位数与 DLL 匹配。