"""由 platformctl 通过 manage.py shell 执行，只初始化管理员和 API Token。"""
import os

from django.contrib.auth import get_user_model
from users.models import Token

User = get_user_model()
user, created = User.objects.get_or_create(username="admin", defaults={
    "is_superuser": True, "email": "admin@localhost",
})
if created:
    user.set_password(os.environ["ADMIN_PASSWORD"])
    user.save()

for kind, writable in (("WRITE", True), ("READ", False)):
    key = os.environ[kind + "_TOKEN_KEY"]
    if not Token.objects.filter(key=key).exists():
        Token.objects.create(user=user, version=2, key=key,
                             token=os.environ[kind + "_TOKEN_SECRET"],
                             write_enabled=writable, description="IaC " + kind)

print("NetBox：管理员与 V2 API Token 已就绪；请在页面创建课程角色、集群、标签和自定义字段。")
