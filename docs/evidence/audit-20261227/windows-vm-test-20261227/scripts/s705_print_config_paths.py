import os,sys
from pathlib import Path
base=next(p for p in Path('C:/kb60').iterdir() if p.is_dir())
os.environ['KB_KNOWLEDGE_ROOT']=r'C:\kb-root60'; os.environ['KB_STORAGE_ROOT']=r'C:\kb-root60'; os.environ['KB_DATA_DIR']=r'C:\kb-root60\系统数据'; os.environ['RAG_DATA_DIR']=r'C:\kb-root60\系统数据'; os.environ['KB_ROOT']=str(base)
sys.path.insert(0,str(base))
import config, config_manager, model_manager
print('CONFIG_KNOWLEDGE_ROOT=',config.KNOWLEDGE_ROOT)
print('CONFIG_BASE=',config.BASE)
print('CONFIG_DATA_DIR=',config.DATA_DIR)
print('CONFIG_LLM_CONFIG=',config.LLM_CONFIG)
print('CONFIG_MANAGER_CFG=',config_manager.CFG)
print('MODEL_MANAGER_CFG=',model_manager.CFG)
print('MODEL_MANAGER_SECRET=',model_manager.SECRET_FILE)
