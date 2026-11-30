# 海洋环境监测数据分析系统

海洋学家、监测工程师和数据分析师共同管理海洋监测站点，记录水质与生物多样性数据，分析生态环境变化趋势后按监测周期编制评估报告。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 站点登记 | `station_register` | 监测站点 | 站点编号、站点名称、所属海域 |
| 水质监测 | `water_quality` | 水质数据 | 监测站点、水温读数、盐度读数 |
| 浮游生物调查 | `plankton_survey` | 浮游生物记录 | 调查站点、网具型号、采样深度 |
| 底栖生物调查 | `benthos_survey` | 底栖生物记录 | 调查站点、底质类型、采样工具 |
| 沉积物分析 | `sediment_analysis` | 沉积物样品 | 采样站点、采样深度、粒度组成 |
| 沉积物柱芯 | `sediment_core` | 柱芯母芯 | 柱芯编号、采样站点、实取长度cm |
| 柱芯分样清单 | `core_aliquot` | 柱芯分样 | 母芯编号、起止深度、化验用途、样袋编号 |
| 实验室签收单 | `lab_receipt` | 签收凭据 | 实验室名称、送样类型、样袋编号、退件去向 |
| 母芯污染标记 | `core_contamination` | 污染标记 | 关联样袋编号、污染深段、处置说明 |
| 营养盐监测 | `nutrient_monitor` | 营养盐数据 | 监测站点、硝酸盐浓度、磷酸盐浓度 |
| 赤潮预警 | `red_tide_alert` | 赤潮记录 | 发生海域、优势藻种、藻密度 |
| 海气观测 | `meteorological_obs` | 气象数据 | 观测站点、风速读数、风向数据 |
| 海流测量 | `current_measure` | 海流数据 | 测量站点、流速数据、流向数据 |
| 生物多样性评估 | `biodiversity_index` | 评估记录 | 评估区域、Shannon指数、Simpson指数 |
| 污染源排查 | `pollution_source` | 排查记录 | 排查区域、污染类型、疑似来源 |
| 栖息地制图 | `habitat_map` | 栖息地图层 | 图层名称、覆盖海域、底质类型 |
| 设备部署 | `equipment_deploy` | 设备记录 | 设备编号、设备类型、部署站点 |
| 数据校准 | `data_calibration` | 校准记录 | 仪器编号、校准项目、标准值 |
| 调查航次 | `research_voyage` | 航次档案 | 航次编号、调查海域、起止日期 |
| 模型模拟 | `model_simulation` | 模拟记录 | 模拟主题、模型类型、输入参数 |
| 评价报告 | `assessment_report` | 报告档案 | 报告标题、监测周期、评价海域 |
| 协作单位 | `cooperation_unit` | 协作档案 | 单位名称、协作内容、协作周期 |

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。

## 柱芯分样与污染证据链

沉积物分析只登记样品记录，柱芯批量分样另以四张凭据表留痕，服务分别在
`app/services/sediment_core.py`、`core_aliquot.py`、`lab_receipt.py`、`core_contamination.py`：

- **柱芯分样清单**是污染源排查可领用的分样凭据：同一母芯、同一化验用途的分样深度区间
  按半开区间 `[起, 止)` 判定，重叠拒绝、端点相接允许；分段端点越过母芯实取长度拒绝。
- **实验室签收单**：同一实验室复送必须关联原签收单且样袋完全一致，不得借复送夹带新的
  实际样品；退件必须在动作备注写明`退件去向`，否则不予受理。
- **母芯污染标记**迟到时，分样清单读取会把深段相交的分样派生为`停用待补采`
  （`污染标记=停用补采`、`可作正常证据=false`），未相交深段保持正常可用。
- **污染源排查**的`确认来源`必须关联重金属送检样袋与落在实际深段内的关联深段；
  处理中签收单未闭环、退件无去向、分样已挂污染标记或已处置的，一律拦截，
  污染样不能算进正常证据，须改凭补采样重新立案。
- 处置类动作（退件、完成处置、解除标记）通过动作接口的 `remark` 携带去向/处置说明，
  支持 `字段:值` 或 JSON 两种写法。

种子数据内置 C8 场景（母芯 30cm，0-20 与 20-30cm 两段分样，两个实验室处理中的签收单）。
完整规则核对脚本：

```bash
WORKBENCH_DB=/tmp/verify_core.sqlite3 \
  backend/.venv/bin/python -I scripts/verify_core_workflow.py
```
