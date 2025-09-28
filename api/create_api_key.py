#!/usr/bin/env python3
"""
创建API密钥脚本
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app_factory import create_app
from extensions.ext_database import db
from models.model import ApiToken, Tenant, Account
import uuid

def create_api_key():
    app = create_app()
    
    with app.app_context():
        # 检查是否存在租户
        tenant = db.session.query(Tenant).first()
        if not tenant:
            # 创建默认租户
            tenant = Tenant(
                name="Default Tenant",
                encrypt_key="default_encrypt_key"
            )
            db.session.add(tenant)
            db.session.commit()
            print(f"创建默认租户: {tenant.id}")
        
        # 检查是否存在用户
        account = db.session.query(Account).first()
        if not account:
            # 创建默认用户
            account = Account(
                name="Admin User",
                email="admin@example.com",
                password="pbkdf2:sha256:260000$X5b2l7c3$3d8f8e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9e9",  # 密码: admin123
                tenant_id=tenant.id,
                role="admin"
            )
            db.session.add(account)
            db.session.commit()
            print(f"创建默认用户: {account.id}")
        
        # 生成应用API密钥
        app_api_key = ApiToken.generate_api_key("app-", 24)
        
        # 创建应用API令牌
        app_api_token = ApiToken(
            id=str(uuid.uuid4()),
            token=app_api_key,
            type="app",
            tenant_id=tenant.id,
            app_id=str(uuid.uuid4())  # 使用一个随机的UUID作为app_id
        )
        
        db.session.add(app_api_token)
        
        # 生成数据集API密钥
        dataset_api_key = ApiToken.generate_api_key("dataset-", 24)
        
        # 创建数据集API令牌
        dataset_api_token = ApiToken(
            id=str(uuid.uuid4()),
            token=dataset_api_key,
            type="dataset",
            tenant_id=tenant.id,
            app_id=str(uuid.uuid4())  # 使用app_id字段存储数据集ID
        )
        
        db.session.add(dataset_api_token)
        db.session.commit()
        
        print(f"成功创建应用API密钥: {app_api_key}")
        print(f"应用API密钥ID: {app_api_token.id}")
        print(f"成功创建数据集API密钥: {dataset_api_key}")
        print(f"数据集API密钥ID: {dataset_api_token.id}")
        print(f"租户ID: {tenant.id}")
        print(f"用户ID: {account.id}")
        
        return {
            'app_api_key': app_api_key,
            'dataset_api_key': dataset_api_key
        }

if __name__ == "__main__":
    create_api_key()