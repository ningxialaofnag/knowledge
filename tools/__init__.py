"""工具层：模型能调用的每一个能力都在这里注册。

约定：
  - 每个模块用 @tool 装饰器注册，import 即生效
  - 只读工具 permission='read'，会产生文件/写库的用 'write'，不可逆的用 'danger'
  - 工具自己不要把异常吞掉，抛出来由 registry 统一转成 error 回灌给模型
"""
