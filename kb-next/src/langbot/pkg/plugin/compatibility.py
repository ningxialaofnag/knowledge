from langbot_plugin.utils.version_compat import check

from ..api.application.contracts import ApplicationAPIError, ApplicationAPIException
from ..i18n import t
from ..product.version import UPSTREAM_VERSION


# 插件生态按上游 LangBot 4.x 声明兼容范围；产品版本 0.1.x 不改变内核版本语义。
def compatibility(manifest):
    return check(manifest, UPSTREAM_VERSION)


def incompatible(details, message):
    return ApplicationAPIException(
        ApplicationAPIError(
            'plugin_incompatible_langbot_version',
            message,
            409,
            details,
        )
    )


def incompatible_package(details):
    return incompatible(
        details,
        t(
            'The declared LangBot version range is incompatible with the current version ({current})',
            current=details['current'],
        ),
    )


def compatible_release(detail):
    if not detail.get('compatible_version'):
        raise incompatible(
            dict(current=UPSTREAM_VERSION, min=None, max=None, status='incompatible'),
            t('No plugin version is compatible with this LangBot version'),
        )
    return detail['compatible_version']
