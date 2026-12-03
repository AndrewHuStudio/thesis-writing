import {
  AimOutlined, ApartmentOutlined, AuditOutlined, BlockOutlined, BranchesOutlined,
  ClusterOutlined, EyeOutlined, FileSearchOutlined, ForkOutlined, FormOutlined,
  GatewayOutlined, LayoutFilled, ProfileFilled, TeamOutlined,
} from '@ant-design/icons';

export const roles = {
  task: ['需求分析智能体', 'avatar-task.png'],
  gcn: ['平面拓扑智能体', 'avatar-gcn.png'],
  topology: ['平面拓扑智能体', 'avatar-gcn.png'],
  generation: ['平面生成智能体', 'avatar-generation.png'],
  evaluation: ['方案审查智能体', 'avatar-evaluation.png'],
};

export const tools = {
  read_brief: ['读取任务书', FileSearchOutlined],
  interpret_brief: ['解读空间需求', FileSearchOutlined],
  interpret_journeys: ['解读使用流线', BranchesOutlined],
  resume: ['打开需求草稿', FileSearchOutlined], analyze: ['读取首层配置', FileSearchOutlined],
  confirm_site: ['核对红线与进场点', AimOutlined], edit_site: ['更新场地几何', FormOutlined],
  clear_redline: ['撤下当前红线', FormOutlined], suggest_redline: ['推算暂定红线', BlockOutlined],
  revise_space: ['重算空间面积', FormOutlined], recommend_cases: ['查找参考案例', FileSearchOutlined],
  select_cases: ['记录案例选择', FormOutlined], retrieve_standards: ['从项目自建知识库检索规范原页', FileSearchOutlined],
  confirm_standards: ['记录条文核对结果', AuditOutlined], release: ['校验需求交接包', AuditOutlined],
  draft_program: ['拟定空间清单', FormOutlined],
  access_gcn: ['连通关系预测', ApartmentOutlined],
  boundary_layout_gcn: ['边界布局预测', BlockOutlined],
  apiyi_layout_advice: ['模型拓扑建议', ClusterOutlined],
  ai_topology_advice: ['结合项目条件组织连通关系', ClusterOutlined],
  validate_topology: ['核对空间拓扑与流线', AuditOutlined],
  corridor_search: ['走廊搜索', BranchesOutlined],
  room_placement: ['房间落位', LayoutFilled],
  geometry_audit: ['几何质检', AuditOutlined],
  room_summary: ['房间统计', ProfileFilled],
  route_graph: ['路径分析', ForkOutlined],
  sight_line: ['入口视线分析', EyeOutlined],
  flow_overlap: ['流线重叠分析', GatewayOutlined],
  patient_simulation: ['客流情景模拟', TeamOutlined],
  读取项目空间清单: ['读取项目空间清单', FileSearchOutlined],
  解析清单请求: ['解析清单请求', FormOutlined],
};
