# LCY现代样本识别器维护规则

研究者最新指示优先。项目入口为 F:/ING/2026论文思路再探讨/README.md，统一历史为同目录 CHANGE_HISTORY.md；不新建重复历史或阶段交接。写库前备份，保留后续团队工作。密钥与个人数据不读、不分享。本文件不授权子代理、自动消息或模型调用。

主库 data/project.sqlite，images 双图，rules 独立冻结，data/runs 原响应、data/external_reviews AI纠正、人工历史与批次保留。模型完成、AI纠正、草稿和人工确认分别记录。成员JSON合并须保留来源及冲突处理，不用成员库覆盖主库。只允许qwen3.7-plus，当前整理不调用API。data/private不读、不分享。字典来源路径由project_paths.json配置；不能直接覆盖rules。
