"""
MCP 客户端管理器
提供全局的 MCP 客户端实例管理，避免每次调用都重新创建会话
"""

import threading
import time
from typing import Optional, Dict, Any
from contextlib import ExitStack
import logging

from core.mcp.mcp_client_persistent import PersistentMCPClient

logger = logging.getLogger(__name__)


class MCPClientManager:
    """MCP 客户端管理器 - 单例模式"""
    
    _instance: Optional['MCPClientManager'] = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance
    
    def __init__(self):
        if hasattr(self, '_initialized'):
            return
            
        self._clients: Dict[str, PersistentMCPClient] = {}
        self._client_locks: Dict[str, threading.Lock] = {}
        self._cleanup_thread: Optional[threading.Thread] = None
        self._stop_cleanup = False
        self._initialized = True
        
        # 启动清理线程
        self._start_cleanup_thread()
    
    def _start_cleanup_thread(self):
        """启动清理线程"""
        if self._cleanup_thread is None or not self._cleanup_thread.is_alive():
            self._cleanup_thread = threading.Thread(
                target=self._cleanup_loop,
                daemon=True,
                name="mcp-client-cleanup"
            )
            self._cleanup_thread.start()
    
    def _cleanup_loop(self):
        """清理循环"""
        while not self._stop_cleanup:
            try:
                time.sleep(60)  # 每分钟检查一次
                self._cleanup_idle_clients()
            except Exception as e:
                logger.exception("Error in MCP client cleanup loop")
    
    def _cleanup_idle_clients(self):
        """清理空闲客户端"""
        current_time = time.time()
        clients_to_remove = []
        
        for key, client in self._clients.items():
            if client.should_cleanup():
                clients_to_remove.append(key)
        
        for key in clients_to_remove:
            try:
                client = self._clients.pop(key, None)
                if client:
                    client.close()
                self._client_locks.pop(key, None)
                logger.info(f"Cleaned up idle MCP client: {key}")
            except Exception as e:
                logger.exception(f"Error cleaning up client {key}")
    
    def _get_client_key(
        self,
        server_url: str,
        provider_id: str,
        tenant_id: str,
        **kwargs
    ) -> str:
        """获取客户端唯一标识符"""
        # 包含关键参数以确保相同配置的客户端复用
        key_parts = [
            server_url,
            provider_id,
            tenant_id,
            str(kwargs.get('authed', True)),
            str(kwargs.get('for_list', False)),
            str(sorted(kwargs.get('headers', {}).items()) if kwargs.get('headers') else ''),
        ]
        return '|'.join(key_parts)
    
    def get_client(
        self,
        server_url: str,
        provider_id: str,
        tenant_id: str,
        **kwargs
    ) -> PersistentMCPClient:
        """获取或创建持久化的 MCP 客户端"""
        client_key = self._get_client_key(server_url, provider_id, tenant_id, **kwargs)
        
        # 确保每个客户端有独立的锁
        if client_key not in self._client_locks:
            with self._lock:
                if client_key not in self._client_locks:
                    self._client_locks[client_key] = threading.Lock()
        
        with self._client_locks[client_key]:
            # 检查是否已存在客户端
            if client_key in self._clients:
                client = self._clients[client_key]
                if client.is_healthy():
                    return client
                else:
                    # 客户端不健康，移除并重新创建
                    try:
                        client.close()
                    except Exception:
                        pass
                    self._clients.pop(client_key, None)
            
            # 创建新的持久化客户端
            client = PersistentMCPClient(
                server_url=server_url,
                provider_id=provider_id,
                tenant_id=tenant_id,
                **kwargs
            )
            self._clients[client_key] = client
            
            return client
    
    def close_client(
        self,
        server_url: str,
        provider_id: str,
        tenant_id: str,
        **kwargs
    ):
        """关闭指定的客户端"""
        client_key = self._get_client_key(server_url, provider_id, tenant_id, **kwargs)
        
        with self._client_locks.get(client_key, threading.Lock()):
            client = self._clients.pop(client_key, None)
            if client:
                try:
                    client.close()
                except Exception as e:
                    logger.exception(f"Error closing client {client_key}")
    
    def close_all(self):
        """关闭所有客户端"""
        with self._lock:
            self._stop_cleanup = True
            
            for key, client in list(self._clients.items()):
                try:
                    client.close()
                except Exception as e:
                    logger.exception(f"Error closing client {key}")
            
            self._clients.clear()
            self._client_locks.clear()
    
    def get_stats(self) -> Dict[str, Any]:
        """获取客户端统计信息"""
        return {
            "total_clients": len(self._clients),
            "client_keys": list(self._clients.keys())
        }


# 全局管理器实例
_client_manager = MCPClientManager()


def get_persistent_mcp_client(
    server_url: str,
    provider_id: str,
    tenant_id: str,
    **kwargs
) -> PersistentMCPClient:
    """
    获取持久化的 MCP 客户端
    
    这是主要的入口函数，所有需要 MCP 客户端的地方都应该使用这个函数
    """
    return _client_manager.get_client(server_url, provider_id, tenant_id, **kwargs)


def close_mcp_client(
    server_url: str,
    provider_id: str,
    tenant_id: str,
    **kwargs
):
    """关闭指定的 MCP 客户端"""
    _client_manager.close_client(server_url, provider_id, tenant_id, **kwargs)


def close_all_mcp_clients():
    """关闭所有 MCP 客户端"""
    _client_manager.close_all()


def get_mcp_client_stats():
    """获取客户端统计信息"""
    return _client_manager.get_stats()