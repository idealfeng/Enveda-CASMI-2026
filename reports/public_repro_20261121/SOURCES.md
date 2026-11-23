# 11 月 21 日公开方案与附件核验

本轮在 Kaggle 公开 Notebook 清单、源码和数据集文件接口核对版本。清单的 `scoreDescending` 返回了候选顺序，响应未附分数。下表的分数证据来自作者公开记录，团队自己的正式读回另存。

| 公开方案 | 已核源码与分数证据 | 复现判断 |
| --- | --- | --- |
| Taeyang Network + FR + P5 | V2，SHA256 `82a14431a2b4c59d9fe0f3d1423519747f9a77d8f8e2d5eb010aab7a6610152a`。作者记录 11 月 17 日的公开分数为 0.495 | Alex V3 的 19 个可执行单元与 Taeyang V2 逐单元同序、文本完全相同。Alex 公布自己的 0.495 提交编号 58517542 |
| Helios public demo | V3，SHA256 `87068208df0eb8f1c870503c1ea1436c670eec2f1b6f4cacbda4230f55093a1a`，标题 0.496 | 公开附件含接口演示参数。联合排序模型为合成拟合，M5 说明确认原比赛训练权重缺失 |
| Apex 0498 Sovereign / V606 | jtheyogi V1 和 k3rn3l V2 同一源码 SHA256 `01760bd86908fa5a6f0a784405a4b6bff7a0b8f41b7199c36fd828fca234b738`。标题写 0.498，内容保留 Taeyang 0.495 的说明 | 代码相对 Taeyang V2 只改第 22 个索引的单元。增加 LOTUS 天然产物标识、谱库证据升首和 NP 分差升首。两份外部元数据挂载 LOTUS，使用不同镜像。尚缺能把 0.498 与该源码和准确附件绑定的作者提交证据 |

[Taeyang V2 源码](sources/taeyangg4__casmi26-lb-0-495-network-fr-p5-tail/source.ipynb) · [Alex V3 源码](sources/alexchilton__casmi26-0-495-what-moved-the-board-60-arms/source.ipynb) · [独立分数证据及代码比对](sources/alex_independent_score_evidence.json) · [Helios M5 演示说明](sources/asset_heliosli__casmi26-m5-v2d/README_PUBLIC_DEMO.md) · [Helios 联合排序演示说明](sources/asset_heliosli__casmi26-joint-ranker/README_PUBLIC_DEMO.md)

另一个 0.498+ 题名 `adityaraj0612/casmi26-exp320-sovereign-0498-apex` 在 V1 首段明确将 0.498+ / 0.500+ 写为目标。它在上述排序与锚定之外再加训练谱检索和第二名策略，属于独立变化。 [Exp320 V1 首段](sources/adityaraj0612__casmi26-exp320-sovereign-0498-apex/cells/00.md)

## Apex 复现预检

官方 Notebook 接口本次只读复核返回 jtheyogi V1 和 k3rn3l V2 均 COMPLETE，版本与已存源码一致。接口没有给出公开评分或相应比赛提交编号。两版本使用不同 Kaggle 运行镜像，复现时需注明所选版本及镜像。

19 个可执行单元均通过 Python 编译。相对 Taey V2 的唯一排名代码差异位于索引 22。用原函数实际读入 LOTUS V2，149,983 个 `inchikey14` 均可用。三道合成小样分别通过谱库标记升首、天然产物加分升首和首位保持，两个升首例均把原首位留在第 2。这一预检覆盖新增规则及附件读取。Apex 隐藏全链仍需通过正式 Notebook 运行验证。原函数会在错误时退回 CUSTOM 输出，验证时应核对实际 `MERGE_REPORT` 状态与 LOTUS 生效记录。[Apex 原单元](sources/jtheyogi__enveda-casmi26-apex-0498-sovereign/cells/22.py) · [LOTUS V2 下载指纹](../../assets/kaggle/qwertykeypadapple/casmi26-lotus-candidates/v2/DOWNLOAD_MANIFEST.json) · [上游归属](https://zenodo.org/records/19360665)

Kaggle LOTUS V2 页面标为 CC0，其 README 引用的确切上游冻结导出 19360665 则在 Zenodo 和 DataCite 登记为 CC BY 4.0。递交材料应注明 Adriano Rutz、Jonathan Bisson、Pierre-Marie Allard、上游 DOI、CC BY 4.0 及下游整理步骤。[Zenodo 原记录](https://zenodo.org/api/records/19360665) · [DataCite 权利字段](https://api.datacite.org/dois/10.5281/zenodo.19360665)

提交复现若沿用团队 Taey 对照的 117 条 GNPS 排除口径，需将该排除记录为复现的参考库差异。新榜分可用于测量整版配方的实效。将各升首规则的收益单独归因，需要固定 LOTUS 挂载和 AB 参考条件后再做对照。

## GNPS 外部谱库的来源与许可

`taeyangg4/casmi26-extlib-gnps-full` V1 在文件接口公开可读，共 5 个文件。发布方的 `BUILD.json` 和数据集说明一致记录 198,581 条参考谱、147,414 个结构。其中 194,652 条来自 MULTIPLEX-SYNTHESIS-LIBRARY-ALL，其余 3,929 条来自发布方列出的公共 GNPS、MassBank、MoNA、MSnLib、MS2DeepScore 和 MassSpecGym 发布。元数据字段包括来源库、原记录 ID 和许可证。两份峰数组各 101,673,600 字节。发布方同时提供了文件 SHA256 清单。数据集汇编标注 CC BY-NC-SA 4.0，上游许可证按记录分别适用。 [Kaggle 数据集](https://www.kaggle.com/datasets/taeyangg4/casmi26-extlib-gnps-full) · [版本和许可元数据](sources/asset_taeyangg4__casmi26-extlib-gnps-full/api_dataset_view.json) · [来源统计](sources/asset_taeyangg4__casmi26-extlib-gnps-full/BUILD.json) · [发布方指纹](sources/asset_taeyangg4__casmi26-extlib-gnps-full/SHA256SUMS)

其中 117 条标为 `gnps2:GNPS-NIST14-MATCHES`。发布方说明这些来自 GNPS 的公开匹配库，并声明汇编未包含 NIST 库本身的谱。GNPS 的记录例子展示了由贡献者提供、通过 NIST14 比对注释的谱，GNPS 文档说明直接贡献谱默认使用 CC0。证据支持区分公开贡献谱与商业 NIST 库。上游每条记录的完整权利链、比赛主办方对这 117 条匹配注释的个别裁定、本汇编在奖项阶段的使用许可均未在此次读回得到确认。主办方明确排除商业 NIST 数据和由其训练的模型，另对 permissive MassSpecGym 权重给出了许可说明。 [GNPS 原始记录](https://gnps.ucsd.edu/ProteoSAFe/gnpslibrary.jsp?library=GNPS-NIST14-MATCHES) · [GNPS 谱库文档](https://ccms-ucsd.github.io/GNPSDocumentation/browselibraries/) · [主办方 NIST 说明](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/744470) · [主办方 MassSpecGym 说明](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/discussion/742991) · [官方规则](https://www.kaggle.com/competitions/enveda-CASMI26-molecule-id-mass-spectra/rules)

已对下载的 `ext_meta.parquet` 实际扫描。198,581 行全部有来源 ID，含 NIST 字样的库来源只有上述 117 行。117 个 ID 均为 GNPS 的 `CCMSLIB` accession。许可证字段的 194,652 个主库条目使用 GNPS 贡献谱与传播型谱库的统一说明，其余 3,929 行指向各来源谱库的许可说明。 [实际元数据行级核对](sources/asset_taeyangg4__casmi26-extlib-gnps-full/row_provenance_audit.json)

## FR 3–25 训练权重

`taeyangg4/casmi26-fr3to25-clean` V1 声明 `fr_model.pt` 由发布方代码训练。训练用谱来自比赛训练集，负候选来自训练结构、公开结构库和原候选池。最佳 checkpoint 为第 9 轮，767,942 参数。发布方解释仅复用 agentili 的 FR 特征与架构代码，训练权重独立，并附训练脚本、输入指纹、日志和校验和。推理只重排第 3–25 位，保留前两位。Kaggle 数据集标注 CC BY-NC-SA 4.0。 [Kaggle 数据集](https://www.kaggle.com/datasets/taeyangg4/casmi26-fr3to25-clean) · [训练来源](sources/asset_taeyangg4__casmi26-fr3to25-clean/SOURCE.md) · [训练数据与配置指纹](sources/asset_taeyangg4__casmi26-fr3to25-clean/train_provenance.json) · [发布方指纹](sources/asset_taeyangg4__casmi26-fr3to25-clean/SHA256SUMS)
