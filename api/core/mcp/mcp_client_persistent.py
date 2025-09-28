import logging
from collections.abc import Callable
from contextlib import AbstractContextManager, ExitStack
from types import TracebackType
from typing import Any, Optional, cast
from urllib.parse import urlparse
import threading
import time

from core.mcp.client.sse_client import sse_client
from core.mcp.client.streamable_client import streamablehttp_client
from core.mcp.error import MCPAuthError, MCPConnectionError
from core.mcp.session.client_session import ClientSession
from core.mcp.types import Tool

logger = logging.getLogger(__name__)


class PersistentMCPClient:
    """
    持久化 MCP 客户端，避免每次请求后都关闭浏览器会话
    解决浏览器自动化 MCP server 中网页自动关闭的问题
    """
    
    def __init__(
        self,
        server_url: str,
        provider_id: str,
        tenant_id: str,
        authed: bool = True,
        authorization_code: Optional[str] = None,
        for_list: bool = False,
        headers: Optional[dict[str, str]] = None,
        timeout: Optional[float] = None,
        sse_read_timeout: Optional[float] = None,
        session_timeout: Optional[float] = 300.0,  # 会话超时时间，默认5分钟
    ):
        # 基础配置
        self.provider_id = provider_id
        self.tenant_id = tenant_id
        self.client_type = "streamable"
        self.server_url = server_url
        self.headers = headers or {}
        self.timeout = timeout
        self.sse_read_timeout = sse_read_timeout
        self.session_timeout = session_timeout
        
        # 认证信息
        self.authed = authed
        self.authorization_code = authorization_code
        if authed:
            from core.mcp.auth.auth_provider import OAuthClientProvider
            self.provider = OAuthClientProvider(self.provider_id, self.tenant_id, for_list=for_list)
            self.token = self.provider.tokens()
        
        # 会话管理
        self._session: Optional[ClientSession] = None
        self._streams_context: Optional[AbstractContextManager[Any]] = None
        self._session_context: Optional[ClientSession] = None
        self._exit_stack = ExitStack()
        self._initialized = False
        self._last_used = time.time()
        self._lock = threading.RLock()
        
        # 连接状态监控
        self._connection_thread: Optional[threading.Thread] = None
        self._keep_alive = True
        self._closed = False
        
    def __enter__(self):
        """进入上下文管理器，初始化连接"""
        self._initialize()
        return self
        
    def __exit__(
        self, exc_type: Optional[type], exc_value: Optional[BaseException], traceback: Optional[TracebackType]
    ):
        """退出上下文管理器，但不立即清理资源"""
        # 不立即清理，让连接保持活跃
        pass
    
    def _initialize(self):
        """初始化客户端连接"""
        with self._lock:
            if self._initialized and self._session is not None:
                return
                
            connection_methods = {
                "mcp": streamablehttp_client,
                "sse": sse_client,
            }
            
            parsed_url = urlparse(self.server_url)
            path = parsed_url.path or ""
            method_name = path.rstrip("/").split("/")[-1] if path else ""
            
            if method_name in connection_methods:
                client_factory = connection_methods[method_name]
                self._connect_server(client_factory, method_name)
            else:
                try:
                    self._connect_server(sse_client, "sse")
                except MCPConnectionError:
                    self._connect_server(streamablehttp_client, "mcp")
                    
            self._initialized = True
            self._last_used = time.time()
            
            # 启动连接保活线程
            self._start_keep_alive()
    
    def _connect_server(
        self, client_factory: Callable[..., AbstractContextManager[Any]], method_name: str, first_try: bool = True
    ):
        """连接到 MCP 服务器"""
        from core.mcp.auth.auth_flow import auth
        
        try:
            headers = (
                {"Authorization": f"{self.token.token_type.capitalize()} {self.token.access_token}"}
                if self.authed and self.token
                else self.headers
            )
            
            self._streams_context = client_factory(
                url=self.server_url,
                headers=headers,
                timeout=self.timeout,
                sse_read_timeout=self.sse_read_timeout,
            )
            
            if not self._streams_context:
                raise MCPConnectionError("Failed to create connection context")
                
            if method_name == "mcp":
                read_stream, write_stream, _ = self._exit_stack.enter_context(self._streams_context)
                streams = (read_stream, write_stream)
            else:
                streams = self._exit_stack.enter_context(self._streams_context)
                
            self._session_context = ClientSession(*streams)
            self._session = self._exit_stack.enter_context(self._session_context)
            session = cast(ClientSession, self._session)
            session.initialize()
            
        except MCPAuthError:
            if not self.authed:
                raise
            try:
                auth(self.provider, self.server_url, self.authorization_code)
            except Exception as e:
                raise ValueError(f"Failed to authenticate: {e}")
            self.token = self.provider.tokens()
            if first_try:
                return self._connect_server(client_factory, method_name, first_try=False)
    
    def _start_keep_alive(self):
        """启动保活线程"""
        if self._connection_thread is None or not self._connection_thread.is_alive():
            self._connection_thread = threading.Thread(
                target=self._keep_alive_loop, 
                daemon=True,
                name=f"mcp-keep-alive-{self.provider_id}"
            )
            self._connection_thread.start()
    
    def _keep_alive_loop(self):
        """保活循环"""
        while self._keep_alive:
            try:
                time.sleep(30)  # 每30秒检查一次
                
                with self._lock:
                    if not self._initialized or self._session is None:
                        continue
                        
                    # 检查是否超时
                    if time.time() - self._last_used > self.session_timeout:
                        logger.info(f"MCP session timeout for {self.provider_id}, cleaning up...")
                        self._cleanup_internal()
                        continue
                        
                    # 发送ping检查连接
                    try:
                        self._session.send_ping()
                    except Exception as e:
                        logger.warning(f"MCP session ping failed: {e}, reconnecting...")
                        self._reconnect()
                        
            except Exception as e:
                logger.exception("Error in keep-alive loop: %s", e)
                time.sleep(5)  # 出错后等待5秒再试
    
    def _reconnect(self):
        """重新连接"""
        try:
            self._cleanup_internal()
            self._initialized = False
            self._initialize()
        except Exception as e:
            logger.error("Failed to reconnect MCP session: %s", e)
    
    def list_tools(self) -> list[Tool]:
        """列出可用工具"""
        with self._lock:
            self._ensure_connection()
            if not self._session:
                raise ValueError("Session not initialized.")
                
            response = self._session.list_tools()
            self._last_used = time.time()
            return response.tools
    
    def invoke_tool(self, tool_name: str, tool_args: dict) -> Any:
        """调用工具"""
        with self._lock:
            self._ensure_connection()
            if not self._session:
                raise ValueError("Session not initialized.")
                
            result = self._session.call_tool(tool_name, tool_args)
            self._last_used = time.time()
            return result
    
    def _ensure_connection(self):
        """确保连接有效"""
        if not self._initialized or self._session is None:
            self._initialize()
    
    def ping(self):
        """发送ping检查连接"""
        with self._lock:
            if self._session:
                try:
                    self._session.send_ping()
                    self._last_used = time.time()
                    return True
                except Exception:
                    return False
            return False
    
    def is_connected(self) -> bool:
        """检查是否已连接"""
        return self._initialized and self._session is not None
    
    def is_healthy(self) -> bool:
        """检查客户端是否健康"""
        return not getattr(self, '_closed', False) and self._initialized and self._session is not None

    def should_cleanup(self) -> bool:
        """检查是否应该清理客户端（用于空闲清理）"""
        return time.time() - self._last_used > self.session_timeout

    def close(self):
        """手动关闭连接"""
        with self._lock:
            self._keep_alive = False
            self._cleanup_internal()
    
    def _cleanup_internal(self):
        """内部清理方法"""
        try:
            self._closed = True
            if self._exit_stack:
                self._exit_stack.close()
        except Exception as e:
            logger.exception("Error during cleanup: %s", e)
        finally:
            self._session = None
            self._session_context = None
            self._streams_context = None
            self._initialized = False
    
    def __del__(self):
        """析构函数，确保资源清理"""
        try:
            self.close()
        except Exception:
            pass

    @classmethod
    def get_client(cls, *args, **kwargs) -> "PersistentMCPClient":
        """获取持久化的客户端实例"""
        from core.mcp.mcp_client_manager import get_persistent_mcp_client
        return get_persistent_mcp_client(*args, **kwargs)