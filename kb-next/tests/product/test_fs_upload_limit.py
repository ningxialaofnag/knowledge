"""B-21：新壳 /api/fs/upload 不应被全局 30MB 请求上限挡住。"""
from __future__ import annotations

from langbot.pkg.api.http.controller.main import FS_UPLOAD_TOTAL_MB, MAX_FILE_SIZE, upload_route_limit


def test_fs_upload_limit_follows_config_and_is_not_30mb():
    limit = upload_route_limit('/api/fs/upload', 'POST')
    assert limit is not None
    assert limit >= 1024 * 1024 * 1024
    assert limit == FS_UPLOAD_TOTAL_MB * 1024 * 1024 + 1024 * 1024
    # 其它 30MB 路由不被顺手放宽
    assert upload_route_limit('/api/v1/artifacts', 'POST') == MAX_FILE_SIZE + 64 * 1024
    assert upload_route_limit('/api/fs/upload', 'GET') is None
