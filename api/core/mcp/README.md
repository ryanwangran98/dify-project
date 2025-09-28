# MCP 持久化客户端使用指南

## 问题背景

在使用浏览器自动化的 MCP server 时，发现每次调用 `navigate` 后网页会自动关闭。这是因为原有的 MCPClient 实现每次都会创建新的会话并在使用后立即清理资源，导致浏览器会话无法保持。

## 解决方案

我们引入了持久化的 MCP 客户端实现，通过以下组件解决该问题：

### 1. PersistentMCPClient

- **文件**: `mcp_client_persistent.py`
- **作用**: 提供持久化的 MCP 客户端，支持会话复用
- **特点**:
  - 保持连接不自动关闭
  - 支持超时清理机制
  - 线程安全的实现

### 2. MCPClientManager

- **文件**: `mcp_client_manager.py`
- **作用**: 全局管理所有 MCP 客户端实例
- **特点**:
  - 单例模式确保全局统一管理
  - 自动清理空闲客户端
  - 支持不同配置的客户端隔离

## 使用方法

### 获取持久化客户端

```python
from core.mcp.mcp_client_manager import get_persistent_mcp_client

# 获取持久化的 MCP 客户端
client = get_persistent_mcp_client(
    server_url="http://localhost:3000",
    provider_id="my-provider",
    tenant_id="my-tenant",
    authed=True,
    headers={"Authorization": "Bearer token"}
)

# 使用客户端
result = client.invoke_tool("navigate", {"url": "https://example.com"})
# 再次调用时，浏览器会话仍然保持
result2 = client.invoke_tool("screenshot", {"selector": "body"})
```

### 关闭客户端

```python
from core.mcp.mcp_client_manager import close_mcp_client

# 关闭特定客户端
close_mcp_client(
    server_url="http://localhost:3000",
    provider_id="my-provider", 
    tenant_id="my-tenant"
)

# 关闭所有客户端
from core.mcp.mcp_client_manager import close_all_mcp_clients
close_all_mcp_clients()
```

## 配置参数

### PersistentMCPClient 参数

- `server_url`: MCP 服务器地址
- `provider_id`: 提供者标识
- `tenant_id`: 租户标识
- `authed`: 是否需要认证（默认 True）
- `headers`: 自定义请求头
- `timeout`: 超时时间（秒）
- `sse_read_timeout`: SSE 读取超时时间（秒）
- `idle_timeout`: 空闲超时时间（秒，默认 300）

### 环境变量

- `MCP_CLIENT_IDLE_TIMEOUT`: 客户端空闲超时时间（秒）
- `MCP_CLIENT_CLEANUP_INTERVAL`: 清理检查间隔（秒）

## 迁移指南

### 原有代码

```python
from core.mcp.mcp_client import MCPClient

with MCPClient(server_url, provider_id, tenant_id, authed=True) as client:
    tools = client.list_tools()
    result = client.invoke_tool("tool_name", tool_args)
```

### 新代码

```python
from core.mcp.mcp_client_manager import get_persistent_mcp_client

client = get_persistent_mcp_client(server_url, provider_id, tenant_id, authed=True)
tools = client.list_tools()
result = client.invoke_tool("tool_name", tool_args)
# 无需手动关闭，由管理器自动管理
```

## 监控和调试

### 获取客户端统计

```python
from core.mcp.mcp_client_manager import get_mcp_client_stats

stats = get_mcp_client_stats()
print(f"活跃客户端数: {stats['total_clients']}")
print(f"客户端标识: {stats['client_keys']}")
```

### 日志配置

```python
import logging
logging.getLogger('core.mcp.mcp_client_manager').setLevel(logging.DEBUG)
logging.getLogger('core.mcp.mcp_client_persistent').setLevel(logging.DEBUG)
```

## 注意事项

1. **内存管理**: 持久化客户端会占用内存，确保配置合理的超时时间
2. **线程安全**: 所有实现都是线程安全的，可以在多线程环境中使用
3. **错误处理**: 客户端会自动处理连接异常，必要时重新建立连接
4. **认证**: 认证信息变更后，需要重新获取客户端实例

## 故障排除

### 浏览器会话仍然关闭

1. 检查 MCP server 是否支持持久化会话
2. 确认没有手动调用 `close_all_mcp_clients()`
3. 查看日志是否有异常信息

### 内存占用过高

1. 调整 `idle_timeout` 参数
2. 检查是否有大量不同配置的客户端实例
3. 确认客户端配置参数是否一致

### 连接问题

1. 检查网络连接
2. 确认 MCP server 正常运行
3. 查看客户端日志获取详细错误信息