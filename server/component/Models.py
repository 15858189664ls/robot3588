#!/usr/bin/python3
# coding=utf-8
###################################################################
  #  _____   _   _____       ___   _____   _____   _____
  # |  _  \ | | /  ___|     /   | /  ___/ /  ___/ /  _  \
  # | |_| | | | | |        / /| | | |___  | |___  | | | |
  # |  ___/ | | | |       / / | | \___  \ \___  \ | | | |
  # | |     | | | |___   / /  | |  ___| |  ___| | | |_| |
  # |_|     |_| \_____| /_/   |_| /_____/ /_____/ \_____/
  #
  # Copyright (c) 2021 Picasso Robot Technology Co., Ltd.
  # All rights reserved.  
  # @author	shun
  # @brief	数据库驱动
###################################################################  

# 导入所需的SQLAlchemy模块
import time
from pymysql import DatabaseError, OperationalError, InterfaceError
from sqlalchemy import CHAR, Column, String, TIMESTAMP, Text, text, create_engine,TEXT, and_, or_, ForeignKey, JSON, DOUBLE, inspect
from sqlalchemy.dialects.mysql import INTEGER, BIGINT
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from sqlalchemy.exc import SQLAlchemyError, InvalidRequestError
from sqlalchemy.schema import CreateColumn
import datetime
import functools
import hashlib
import Config
import threading
from component import Log

# 创建SQLAlchemy的基类
Base = declarative_base()

# 会话管理器，实现会话复用
class SessionManager:
    """会话管理器，避免频繁创建新会话（线程间串行访问）。"""
    _sessionShare = None
    _sessionLock = threading.RLock()
    _nLastTime = 0
    _nCheckInterval = 300  # 5分钟检查一次连接

    @classmethod
    def _SafeRollback(cls, session):
        try:
            if session.in_transaction():
                session.rollback()
        except Exception as e:
            Log.Write("MySQL: rollback failed: {}".format(e), "warning")

    @classmethod
    def _CheckSessionValid(cls, session):
        """检查会话连接是否有效。"""
        try:
            session.execute(text("SELECT 1"))
            return True
        except (OperationalError, DatabaseError, InvalidRequestError) as e:
            Log.Write("MySQL: check connection failed: {}".format(e), "warning")
            return False
        except Exception as e:
            Log.Write("MySQL: unknown check connection error: {}".format(e), "error")
            return False

    @classmethod
    def _CloseSessionUnlocked(cls):
        """在已持有锁时关闭并清空共享会话。"""
        oSession = cls._sessionShare
        cls._sessionShare = None
        if oSession is None:
            return
        try:
            cls._SafeRollback(oSession)
            oSession.close()
            Log.Write("MySQL: close session")
        except Exception as e:
            Log.Write("MySQL: close session failed: {}".format(e), "error")

    @classmethod
    def GetSharedSession(cls):
        """获取共享会话，带连接有效性检查。"""
        with cls._sessionLock:
            nCurrentTime = time.time()
            if (
                cls._sessionShare is not None
                and (nCurrentTime - cls._nLastTime) > cls._nCheckInterval
            ):
                if not cls._CheckSessionValid(cls._sessionShare):
                    Log.Write("MySQL: connection invalid, recreate session")
                    cls._CloseSessionUnlocked()
            if cls._sessionShare is None:
                cls._sessionShare = Session()
                cls._nLastTime = nCurrentTime
                Log.Write("MySQL: create new session")
            return cls._sessionShare

    @classmethod
    def CloseSharedSession(cls):
        """关闭共享会话。"""
        with cls._sessionLock:
            cls._CloseSessionUnlocked()

    @classmethod
    def ResetSharedSession(cls):
        """重置共享会话，强制重新创建连接。"""
        with cls._sessionLock:
            Log.Write("MySQL: reset shared session")
            cls._CloseSessionUnlocked()
            time.sleep(0.05)
    
# 优化数据库重试装饰器，处理InterfaceError和NoneType错误
def databaseRetry(nMaxRetries = 3, nRetryDelay = 0.2):
    """数据库操作重试装饰器（同一把锁串行，避免重连时并发 close）。"""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for nAttempt in range(nMaxRetries + 1):
                try:
                    with SessionManager._sessionLock:
                        return func(*args, **kwargs)
                except (OperationalError, DatabaseError, InterfaceError, InvalidRequestError) as e:
                    if nAttempt == nMaxRetries:
                        Log.Write(
                            "MySQL: database operation failed, max retries reached: {}: {}".format(
                                nMaxRetries, e,
                            ),
                            "error",
                        )
                        raise
                    Log.Write(
                        "MySQL: database operation failed, retry {}: {}".format(
                            nAttempt + 1, e,
                        ),
                        "warning",
                    )
                    with SessionManager._sessionLock:
                        SessionManager._CloseSessionUnlocked()
                    time.sleep(nRetryDelay)
                except Exception as e:
                    sErr = str(e)
                    bConnErr = (
                        "unpack_from" in sErr
                        or "buffer" in sErr
                        or "pymysql" in sErr.lower()
                        or "mysql" in sErr.lower()
                        or "connection" in sErr.lower()
                        or "NoneType" in sErr
                        or "settimeout" in sErr
                        or "unexpected state change" in sErr.lower()
                        or "can't be called here" in sErr.lower()
                    )
                    if not bConnErr:
                        Log.Write("MySQL: database operation unknown error: {}".format(e), "error")
                        raise
                    if nAttempt == nMaxRetries:
                        Log.Write(
                            "MySQL: database connection error, max retries reached: {}: {}".format(
                                nMaxRetries, e,
                            ),
                            "error",
                        )
                        raise
                    Log.Write(
                        "MySQL: database connection error, retry {}: {}".format(
                            nAttempt + 1, e,
                        ),
                        "warning",
                    )
                    with SessionManager._sessionLock:
                        SessionManager._CloseSessionUnlocked()
                    time.sleep(nRetryDelay)
            return None
        return wrapper
    return decorator

engine = create_engine(Config.DATABASE_URL,
    pool_pre_ping = True,       # 测试连接是否可用
    pool_recycle = 3600,        # 每小时重置连接
    pool_size = 10,              # 连接池的大小
    max_overflow = 10,          # 允许超出 pool_size 的连接数
    pool_timeout = 5,          # 连接池超时时间
    
    # 性能配置
    echo = False,               # 不显示SQL（生产环境）
    echo_pool = False,          # 不显示连接池日志
    
    # MariaDB 特定配置
    isolation_level = "READ COMMITTED",  # 事务隔离级别
    
    # 连接参数
    connect_args = {
        "connect_timeout" : 10, # 连接超时
        "read_timeout" : 30,    # 读取超时
        "write_timeout" : 30,   # 写入超时
        "init_command" : "SET NAMES utf8mb4",  # 初始化命令
        "local_infile" : 1,     # 允许本地文件导入
    }
)

Session = sessionmaker(
    bind = engine,
    autocommit = False,        # 不自动提交
    autoflush = False,         # 不自动flush
    expire_on_commit = False,  # 提交后不使实例过期
)

# 定义一个抽象基类，用于其他模型类的继承
class BaseModel(Base):
    __abstract__ = True

    # 定义ID字段，作为主键
    ID = Column(INTEGER(11), primary_key = True, autoincrement = True, comment = 'ID')
    # 定义创建时间戳字段，默认为当前时间
    CREATE_TIMESTAMP = Column(TIMESTAMP, nullable = False, server_default = text("CURRENT_TIMESTAMP"), comment = '创建时间戳')
    # 定义更新时间戳字段，默认为当前时间，每次更新时自动更新
    UPDATE_TIMESTAMP = Column(TIMESTAMP, nullable = False, server_default = text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), comment = '更新时间戳')
    # 定义删除时间戳字段，NULL表示未删除
    DELETE_TIMESTAMP = Column(TIMESTAMP, comment = '删除时间戳，NULL表示未删除')

    def ListBaseField(self):
        return ['ID', 'CREATE_TIMESTAMP', 'UPDATE_TIMESTAMP', 'DELETE_TIMESTAMP']
    
    def ListOwnField(self):
        return [item for item in  self.__table__.columns.keys() if item not in self.ListBaseField()]
    
    @databaseRetry()   
    def GetLatest(self, listField = None, sOrderBy = "ID"):
        """
        获取最新的一条记录，支持按字段排序

        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，如 "ID", "CREATE_TIMESTAMP", "UPDATE_TIMESTAMP"
        :return: 返回最新的一条记录对象或 None
        """
        session = SessionManager.GetSharedSession()
        with session:
            if isinstance(listField, list) and len(listField) > 0:
                listColumn = [getattr(type(self), field) for field in listField]
                query = session.query(*listColumn)
            else:
                query = session.query(type(self))

            return query.filter(getattr(type(self), "DELETE_TIMESTAMP").is_(None)) .order_by(getattr(type(self), sOrderBy).desc()).first()

    @databaseRetry()
    def GetById(self, nId, listField = None):
        """
        通过id查询记录

        :param id: 记录的ID
        :param listField: 可选参数，指定要查询的字段列表
        :return: 返回查询结果
        """
        session = SessionManager.GetSharedSession()
        with session:
            # 获取指定字段
            if isinstance(listField, list) and len(listField)>0:
                listColumn = [getattr(type(self), field) for field in listField]
                return session.query(*listColumn).filter(type(self).ID == nId).first()
            
            # 查询所有字段
            return session.query(type(self)).filter(type(self).ID == nId).first()
    
    @databaseRetry()
    def AllByListId(self, listId, sField = "ID", listField = None, sOrderBy = "ID", bDesc = True, bQueryDelete = True, bOrder = False):
        """
        通过id数组查询记录

        :param listId: 记录的ID数组
        :param sField: 查询字段，默认为 "ID"
        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :param bQueryDelete: 是否查询已删除的数据，默认为 True（查询所有数据，包括已删除）
        :return: 返回查询结果
        """
        session = SessionManager.GetSharedSession()
        with session:
            if isinstance(listField, list) and len(listField) > 0:
                listColumn = [getattr(type(self), f) for f in listField]
                query = session.query(*listColumn)
            else:
                query = session.query(type(self))

            # 构建查询条件
            listCondition = [getattr(type(self), sField).in_(listId)]

            # 如果不查询已删除的数据，则添加过滤条件
            if not bQueryDelete:
                listCondition.append(getattr(type(self), "DELETE_TIMESTAMP") == None)

            query = query.filter(and_(*listCondition))

            # 添加排序
            if bOrder:
                if bDesc:
                    query = query.order_by(getattr(type(self), sOrderBy).desc())
                else:
                    query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
        
    @databaseRetry()
    def AllByList(self, listData, sField="ID", listField = None, sOrderBy = "ID", bDesc = True):
        """
        通过数组查询记录

        :param listData: 记录的ID数组或任意字段数组
        :param sField: 查询字段，默认为 "ID"
        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :return: 返回查询结果
        """
        session = SessionManager.GetSharedSession()
        with session:
            if isinstance(listField, list) and len(listField) > 0:
                listColumn = [getattr(type(self), f) for f in listField]
                query = session.query(*listColumn).filter(
                    and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField).in_(listData))
                )
            else:
                query = session.query(type(self)).filter(
                    and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField).in_(listData))
                )

            # 添加排序
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
             
    @databaseRetry()
    def GetByField(self, sField, objValue, listField = None):
        """
        通过ID查询记录

        :param sField: 记录的查询字段
        :param objValue: 记录的查询值
        :param listField: 可选参数，指定要查询的字段列表
        :return: 返回查询结果
        """
        session = SessionManager.GetSharedSession()
        with session:
            # 查询指定字段
            if isinstance(listField, list) and len(listField)>0:
                listColumn = [getattr(type(self), field) for field in listField]       
                return session.query(*listColumn).filter(and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField) == objValue)).first()
            
            # 查询所有字段
            return session.query(type(self)).filter(and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField) == objValue)).first()
               
    @databaseRetry()
    def GetByFields(self, dictFieldValue, listField=None):
        """
        根据多个字段和对应的值查询首个未删除的记录

        :param dictFieldValue: 字段和对应值的字典，例如 {'field1': 'value1', 'field2': 'value2'}
        :param listField: 可选参数，指定要查询的字段列表
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            listCondition = [getattr(type(self), field) == value for field, value in dictFieldValue.items()]
            listCondition.append(getattr(type(self), "DELETE_TIMESTAMP") == None)
            # 查询指定字段
            if listField and isinstance(listField, list) and len(listField) > 0:
                listColumn = [getattr(type(self), f) for f in listField]
                return session.query(*listColumn).filter(and_(*listCondition)).first()
            
            # 查询所有字段
            return session.query(type(self)).filter(and_(*listCondition)).first()
    
    @databaseRetry()
    def All(self, listField = None, sOrderBy = "ID", bDesc = True, bQueryDelete = False):
        """
        查询所有记录

        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :param bQueryDelete: 是否查询已删除的数据，默认为 False（只查询未删除数据）
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            if isinstance(listField, list) and len(listField) > 0:
                # 获取指定字段的列对象
                listColumn = [getattr(type(self), field) for field in listField]
                # 构建查询
                query = session.query(*listColumn)
            else:
                query = session.query(type(self))

            # 如果不查询已删除的数据，则添加过滤条件
            if not bQueryDelete:
                query = query.filter(type(self).DELETE_TIMESTAMP == None)

            # 添加排序条件
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
                
    @databaseRetry()
    def AllByFields(self, dictFieldValue, listField=None, sOrderBy="ID", bDesc=True):
        """
        根据多个字段和对应的值查询所有未删除的记录

        :param dictFieldValue: 字段和对应值的字典，例如 {'field1': 'value1', 'field2': 'value2'}
        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            listCondition = [getattr(type(self), field) == value for field, value in dictFieldValue.items()]
            listCondition.append(getattr(type(self), "DELETE_TIMESTAMP") == None)

            if listField and isinstance(listField, list) and len(listField) > 0:
                # 获取指定字段的列对象
                listColumn = [getattr(type(self), f) for f in listField]
                query = session.query(*listColumn).filter(and_(*listCondition))
            else:
                query = session.query(type(self)).filter(and_(*listCondition))

            # 添加排序条件
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()


    @databaseRetry()
    def AllByField(self, sField, objValue, listField = None, sOrderBy = "ID", bDesc = True):
        """
        查询所有未删除的记录

        :param sField: 查询的字段名
        :param objValue: 字段值
        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            if listField and isinstance(listField, list) and len(listField) > 0:
                # 获取指定字段的列对象
                listColumn = [getattr(type(self), f) for f in listField]
                # 构建查询并添加排序
                query = session.query(*listColumn).filter(
                    and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField) == objValue)  
                )
            else:
                query = session.query(type(self)).filter(
                    and_(getattr(type(self), "DELETE_TIMESTAMP") == None, getattr(type(self), sField) == objValue)
                )

            # 添加排序条件
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
                
    @databaseRetry()
    def AllByFieldRange(self, sField, objMinValue, objMaxValue, listField = None, sOrderBy = "ID", bDesc = True):
        """
        查询指定字段值在给定范围内的所有未删除记录

        :param sField: 要过滤的字段名
        :param objMinValue: 字段值的最小范围（包含）
        :param objMaxValue: 字段值的最大范围（包含）
        :param listField: 可选参数，指定要查询的字段列表
        :param sOrderBy: 排序字段，默认为 "ID"
        :param bDesc: 是否降序排序，默认为 True
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            listCondition = [
                getattr(type(self), sField) >= objMinValue,
                getattr(type(self), sField) <= objMaxValue,
                getattr(type(self), "DELETE_TIMESTAMP") == None
            ]

            if listField and isinstance(listField, list) and len(listField) > 0:
                # 获取指定字段的列对象
                listColumn = [getattr(type(self), f) for f in listField]
                query = session.query(*listColumn).filter(and_(*listCondition))
            else:
                query = session.query(type(self)).filter(and_(*listCondition))

            # 添加排序条件
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
        
    @databaseRetry()
    def AllByConditions(self, dictCondition, listField = None, sOrderBy = "ID", bDesc = True):
        """
        根据条件字典查询记录，支持单个值、列表和范围查询

        :param dictCondition: 查询条件字典，格式如下：
                        {
                            'field1': 'value',               # 单值匹配
                            'field2': ['v1', 'v2'],          # IN 查询
                            'field3': {'min': 10, 'max': 20},# 范围查询
                            'field4': None                   # 空值判断
                        }
        :param listField: 可选参数，指定要查询的字段列表
        :param orderBy: 排序字段，默认为 "ID"
        :param isDesc: 是否降序排序，默认为 True
        :return: 返回查询结果列表
        """
        session = SessionManager.GetSharedSession()
        with session:
            # 构建查询条件
            listFilter = []
            for field, value in dictCondition.items():
                column = getattr(type(self), field)

                if isinstance(value, dict) and 'min' in value and 'max' in value:
                    # 范围查询
                    listFilter.append(column.between(value['min'], value['max']))
                elif isinstance(value, list):
                    # IN 查询
                    listFilter.append(column.in_(value))
                elif value is None:
                    # 空值判断
                    listFilter.append(column.is_(None))
                else:
                    # 精确匹配
                    listFilter.append(column == value)

            # 添加未删除条件
            listFilter.append(getattr(type(self), "DELETE_TIMESTAMP") == None)

            if listField and isinstance(listField, list) and len(listField) > 0:
                # 获取指定字段的列对象
                listColumn = [getattr(type(self), f) for f in listField]
                query = session.query(*listColumn).filter(and_(*listFilter))
            else:
                query = session.query(type(self)).filter(and_(*listFilter))

            # 添加排序条件
            if bDesc:
                query = query.order_by(getattr(type(self), sOrderBy).desc())
            else:
                query = query.order_by(getattr(type(self), sOrderBy).asc())

            return query.all()
    
    @databaseRetry()
    def Delete(self, nId):
        """
        软删除记录，将删除时间戳设置为当前时间

        :param nId: 要删除的记录的ID
        """
        session = SessionManager.GetSharedSession()
        with session:
            try:
                session.query(type(self)).filter(type(self).ID==nId).update({"DELETE_TIMESTAMP": datetime.datetime.now()})
                session.commit()

                return nId
            except SQLAlchemyError as e:
                print("delete SQLAlchemyError", e)
                session.rollback()
                return 0

    @databaseRetry()
    def Insert(self, listData):
        """
        使用字典列表插入数据

        :param listData: 要插入的字典列表，每个字典代表一条记录
        """
        session = SessionManager.GetSharedSession()
        with session:
            try:
                if not isinstance(listData, list):
                    listData   = [listData]
                    
                # 将字典列表转换为模型实例
                listRow = [type(self)(**data) for data in listData]

                # 批量插入数据
                session.bulk_save_objects(listRow, return_defaults=True)

                session.flush()

                # 提交事务
                session.commit()

                if len(listRow) == 1:
                    return listRow[0].ID

                return [row.ID for row in listRow]
            except SQLAlchemyError as e:
                print("insert SQLAlchemyError", e)
                session.rollback()
                return []
        
    @databaseRetry()
    def Update(self, listData):
        """
        使用字典列表更新数据

        :param listData: 要更新的字典列表，每个字典代表一条记录
        """
        session = SessionManager.GetSharedSession()
        with session:
            try:
                if not isinstance(listData, list):
                    listData   = [listData]

                session.bulk_update_mappings(type(self), listData)
                
                # 提交事务
                session.commit()

                if len(listData) == 1:
                    return listData[0]["ID"]
                
                return [row["ID"] for row in listData]
            
            except SQLAlchemyError as e:
                print("update SQLAlchemyError", e)
                session.rollback()
                return []
        
    def UpdateOrInsert(self, listData):
        """
        更新或插入数据

        :param listData: 要更新或插入的字典列表，每个字典代表一条记录
        """
        listField = self.ListOwnField()
        listCreate = []
        listUpdate = []
        listId = []
        
        if not isinstance(listData, list):
            listData = [listData]

        for d in listData:
            if "ID" not in d.keys():
                continue

            temp = {}   
            for k in listField:
                if k in d.keys():
                    # if k.startswith("JSON"):
                    #     try:
                    #         temp[k] = json.dumps(d[k], ensure_ascii=False)
                    #     except Exception as ex:
                    #         pass
                    # else:
                    #     temp[k] = d[k]
                    temp[k] = d[k]
            if d["ID"] == 0:
                listCreate.append(temp)
            else:
                temp["ID"] = d["ID"]
                listUpdate.append(temp)

        if len(listCreate) > 0:
            listNewId = self.Insert(listCreate)
            if isinstance(listNewId, list):
                listId.extend(listNewId)
            else:
                listId.append(listNewId)
        
        if len(listUpdate) > 0:
            listNewId = self.Update(listUpdate)
            if isinstance(listNewId, list):
                listId.extend(listNewId)
            else:
                listId.append(listNewId)

        return listId

    def ReplaceById(self, objData, sIdField = "ID", sFields = "NAME", sValues = None, bQueryDelete = True):
        """
        根据当前模型类（self）的ID字段，补充其他字段数据到原始数据中
    
        :param data: 查询结果，可以是单个字典、ORM对象，或字典列表、ORM对象列表
        :param idField: 查询结果中的ID字段名
        :param sFields: 需要添加的字段，可以是单个字段名或逗号分隔的字段名
        :param sValues: fields对应的值的别名，可以是单个字段名或逗号分隔的字段名, 为空则同sFields
        :param bQueryDelete: 是否查询已经删除的记录，默认不查询
        :return: 增加了对应字段的新数据
        """
        if not objData:
            return objData
    
        if sValues is None:
            sValues = sFields
        listField = [f.strip() for f in sFields.split(',')]
        listValue = [v.strip() for v in sValues.split(',')]
    
        # 统一格式为列表处理
        isList = isinstance(objData, list)
        listData = objData if isList else [objData]
    
        # 提取所有ID
        listId = []
        for item in listData:
            if hasattr(item, sIdField):  # 如果是ORM对象
                id_value = getattr(item, sIdField)
            elif isinstance(item, dict) and sIdField in item:  # 如果是字典
                id_value = item[sIdField]
            else:
                id_value = None
            
            if id_value:
                listId.append(id_value)
    
        if not listId:
            return objData
    
        # 构建查询
        modelClass = type(self)
        idColumn = getattr(modelClass, "ID")
        listColumn = [getattr(modelClass, f) for f in listField if hasattr(modelClass, f)]
        query = Session().query(*listColumn, idColumn)
    
        # 添加过滤条件
        query = query.filter(idColumn.in_(listId))
        if not bQueryDelete:
            query = query.filter(getattr(modelClass, "DELETE_TIMESTAMP").is_(None))
    
        result = query.all()
    
        # 转换为dict
        recordDict = {}
        for row in result:
            rowDict = row._asdict()
            recordId = rowDict["ID"]
            recordDict[recordId] = {
                listValue[i]: rowDict.get(listField[i]) 
                for i in range(min(len(listField), len(listValue)))
            }
    
        # 替换字段
        for item in listData:
            if hasattr(item, sIdField):  # 如果是ORM对象
                itemId = getattr(item, sIdField)
            elif isinstance(item, dict) and sIdField in item:  # 如果是字典
                itemId = item[sIdField]
            else:
                itemId = None
                
            if not itemId or itemId not in recordDict:
                for key in listValue:
                    if isinstance(item, dict):
                        item[key] = ""
                    else:
                        setattr(item, key, "")
            else:
                for key in listValue:
                    if isinstance(item, dict):
                        item[key] = recordDict[itemId].get(key, "")
                    else:
                        setattr(item, key, recordDict[itemId].get(key, ""))
    
        return listData if isList else listData[0]

class ENUMS(BaseModel):
    __tablename__ = 'ENUMS'
    __table_args__ = {'comment': '枚举'}

    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='姓名')
    KEY = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='分类')
    VALUE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='值')
    REMAKE = Column(TEXT(collation='utf8mb4_unicode_ci'), comment='说明')
    TYPE = Column(INTEGER, comment='数据类型，0：数字；1：字符串；2：枚举值；3：数组')

class LOG(BaseModel):
    __tablename__ = 'LOG'
    __table_args__ = {'comment': '日志表'}

    USER_ID = Column(INTEGER, comment='用户ID')
    TYPE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='类型')
    TABLE_ID = Column(INTEGER, comment='记录ID')
    TABLE_NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='表名称')
    CONTENT = Column(TEXT(collation='utf8mb4_unicode_ci'), comment='内容')

class PARAMETER(BaseModel):
    __tablename__ = 'PARAMETER'
    __table_args__ = {'comment': '配置'}

    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    REMARK = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='说明')
    VALUE_DEFAULT = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='默认值')
    VALUE_CURRENT = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='当前值')
    TYPE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='值类型')
    KIND = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='值分组')
    VALUE_MIN = Column(DOUBLE, comment='最小值')
    VALUE_MAX = Column(DOUBLE, comment='最大值')
    LIST_ROLE_ID = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='可以修改的角色ID列表')
    IS_INITIALIZE = Column(INTEGER, comment='初始化当前值为默认值')
    ICO = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='图标')

class ROBOT(BaseModel):
    __tablename__ = 'ROBOT'
    __table_args__ = {'comment': '机器人'}

    IP = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='IP')
    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    MAP_NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='地图名称')
    COLOR = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='颜色')
    CAM_IP = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='摄像头IP')
    CAM_MODEL = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='摄像头型号')
    CAM_USERNAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='摄像头用户名')
    CAM_PASSWORD = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='摄像头密码')
    CAM_ZERO_FOCUS = Column(DOUBLE, comment='摄像头焦距0位')
    CAM_ZERO_PITCH = Column(DOUBLE, comment='摄像头俯仰0位')
    CAM_ZERO_YAW = Column(DOUBLE, comment='摄像头航向0位')
    IMAGE_READ_SYSTEM_URL = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='仪表识别系统URL')
    ENV_SENSOR_TYPE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='环境传感器类型')
    ENV_SENSOR_PORT = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='环境传感器串口名称')
    ENV_SENSOR_BAUD = Column(INTEGER, comment='环境传感器串口波特率')
    MILEAGE_MM = Column(BIGINT(20), comment='累计里程(mm)')
    RUNTIME_SEC = Column(BIGINT(20), comment='累计运行时间(秒)')
    REMARK = Column(TEXT(collation='utf8mb4_unicode_ci'), comment='描述')
    STATE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='状态: 未激活；正常；故障；停用')

class STATION(BaseModel):
    __tablename__ = 'STATION'
    __table_args__ = {'comment': '站点'}

    ROBOT_ID = Column(INTEGER, comment='机器人ID')
    NICK_NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='别名')
    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    TYPE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='类型')
    X = Column(DOUBLE, comment='X')
    Y = Column(DOUBLE, comment='Y')
    YAW = Column(DOUBLE, comment='YAW')

class TASK(BaseModel):
    __tablename__ = 'TASK'
    __table_args__ = {'comment': '任务'}

    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    JSON_TEST = Column(JSON, comment='检测点列表ID')
    CYCLE_INTERVAL = Column(INTEGER, comment='循环间隔分钟数')
    CYCLE_COUNT = Column(INTEGER, comment='循环次数')
    CYCLE_START_TIME = Column(TIMESTAMP, comment='循环开始时间')
    CYCLE_DONE = Column(INTEGER, comment='循环已完成次数')
    USER_ID = Column(INTEGER, comment='用户ID')
    STATE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='状态: 进行；完成；取消；暂停')

class TASK_RUN(BaseModel):
    __tablename__ = 'TASK_RUN'
    __table_args__ = {'comment': '任务运行'}

    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    JSON_TEST = Column(JSON, comment='检测项列表')
    TASK_ID = Column(INTEGER, comment='任务ID')
    START_TIME = Column(TIMESTAMP, comment='开始时间')
    STATE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='状态: 进行；完成；取消')
    USER_ID = Column(INTEGER, comment='用户ID')
    REMARK = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='说明')

class TASK_RUN_LOG(BaseModel):
    __tablename__ = 'TASK_RUN_LOG'
    __table_args__ = {'comment': '任务运行日志'}

    TASK_RUN_ID = Column(INTEGER, comment='任务运行ID')
    ROBOT_ID = Column(INTEGER, comment='机器人ID')
    TEST_ID = Column(INTEGER, comment='检测项ID')
    VALUE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='检测项值')
    WARNING = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='告警等级')
    IS_SHOW_WARNING = Column(INTEGER, comment='是否显示告警动画/弹窗')
    URL_IMG_VIS = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='可见光照片地址')
    URL_IMG_IR = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='红外照片地址')
    # >>>>>>>>>> [VOICE_REPORT_PATCH] 声纹（声场）图片地址 BEGIN >>>>>>>>>>
    # 与可见光/红外完全同一套存储逻辑：只存文件名，图片平铺在 PATH_IMG 目录。
    # 已存在的库由 _SyncMissingColumns() 自动 ALTER TABLE 补列，无需手工建表。
    URL_IMG_VOICE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='声纹(声场)照片地址')
    # <<<<<<<<<< [VOICE_REPORT_PATCH] END <<<<<<<<<<
    STATE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='状态: 进行；完成；取消')

class TEST(BaseModel):
    __tablename__ = 'TEST'
    __table_args__ = {'comment': '检测项'}

    JSON_CONFIG = Column(JSON, comment='配置')
    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='名称')
    TYPE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='类型')
    VALUE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='值')
    REMARK = Column(TEXT(collation='utf8mb4_unicode_ci'), comment='描述')

class USER(BaseModel):
    __tablename__ = 'USER'
    __table_args__ = {'comment': '用户'}

    NAME = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='姓名')
    NUMBER = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='工号')
    MOBILE = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='手机')
    PASSWORD = Column(CHAR(255, 'utf8mb4_unicode_ci'), comment='密码（md5 32位小写）')
    JSON_ROLE = Column(JSON, comment='角色列表ID')
    REMARK = Column(TEXT(collation='utf8mb4_unicode_ci'), comment='备注')

class ENV_SENSOR(BaseModel):
    __tablename__ = 'ENV_SENSOR'
    __table_args__ = {'comment': '环境传感器'}

    CO2 = Column(DOUBLE, comment='CO2')
    CH2O = Column(DOUBLE, comment='甲醛')
    TVOC = Column(DOUBLE, comment='TVOC')
    PM25 = Column(DOUBLE, comment='PM2.5')
    PM10 = Column(DOUBLE, comment='PM10')
    TEMPERATURE = Column(DOUBLE, comment='温度')
    HUMIDITY = Column(DOUBLE, comment='湿度')


_DEFAULT_PARAMETERS = (
    {
        "NAME": "CHARGE_ENABLE",
        "REMARK": "充电使能",
        "VALUE_DEFAULT": "0",
        "VALUE_CURRENT": "0",
        "VALUE_MIN": 0,
        "VALUE_MAX": 1,
        "TYPE": "int",
        "KIND": "CONFIG",
        "IS_INITIALIZE": 0,
    },
    {
        "NAME": "CHARGE_THRESHOLD_CHARGE",
        "REMARK": "充电阈值(%)",
        "VALUE_DEFAULT": "20",
        "VALUE_CURRENT": "20",
        "VALUE_MIN": 5,
        "VALUE_MAX": 99,
        "TYPE": "int",
        "KIND": "CONFIG",
        "IS_INITIALIZE": 0,
    },
    {
        "NAME": "CHARGE_THRESHOLD_WORK",
        "REMARK": "恢复工作阈值(%)",
        "VALUE_DEFAULT": "90",
        "VALUE_CURRENT": "90",
        "VALUE_MIN": 40,
        "VALUE_MAX": 99,
        "TYPE": "int",
        "KIND": "CONFIG",
        "IS_INITIALIZE": 0,
    },
    {
        "NAME": "SENSOR_READ_INTERVAL_TIME",
        "REMARK": "环境传感器入库间隔(秒)",
        "VALUE_DEFAULT": "60",
        "VALUE_CURRENT": "60",
        "VALUE_MIN": 1,
        "VALUE_MAX": 86400,
        "TYPE": "int",
        "KIND": "CONFIG",
        "IS_INITIALIZE": 0,
    },
)


def _DatabaseAutoInitEnabled():
    Config.UpdateConfig()
    return bool(int(getattr(Config, "DATABASE_AUTO_INIT", 1) or 1))


def _EnsureDatabaseExists():
    """创建数据库（若不存在）。"""
    sHost = str(getattr(Config, "DATABASE_HOST", "127.0.0.1") or "127.0.0.1")
    sUser = str(getattr(Config, "DATABASE_USER", "") or "")
    sPassword = str(getattr(Config, "DATABASE_PASSWORD", "") or "")
    sDb = str(getattr(Config, "DATABASE_DB", "") or "")
    nPort = int(getattr(Config, "DATABASE_PORT", 3306) or 3306)
    sCharset = str(getattr(Config, "DATABASE_CHARSET", "utf8mb4") or "utf8mb4")
    if not sDb:
        raise ValueError("DATABASE_DB 未配置")

    sUrl = "mysql+pymysql://{}:{}@{}:{}/?charset={}".format(
        sUser, sPassword, sHost, nPort, sCharset,
    )
    oTmpEngine = create_engine(sUrl, pool_pre_ping=True, isolation_level="READ COMMITTED")
    with oTmpEngine.begin() as conn:
        conn.execute(text(
            "CREATE DATABASE IF NOT EXISTS `{}` "
            "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci".format(sDb.replace("`", ""))
        ))
    oTmpEngine.dispose()
    Log.Write("MySQL: database `{}` ready".format(sDb), "info")


def _EnsureTables():
    """按 ORM 模型创建缺失的表。"""
    Base.metadata.create_all(bind=engine, checkfirst=True)
    Log.Write("MySQL: tables checked/created", "info")


def _RenameRobotCamZeroColumns(conn, setExist):
    """旧名 CAM_*_ZERO → CAM_ZERO_*（仅旧有新无时改名）。"""
    for sOld, sNew in (
        ("CAM_FOCUS_ZERO", "CAM_ZERO_FOCUS"),
        ("CAM_PITCH_ZERO", "CAM_ZERO_PITCH"),
        ("CAM_YAW_ZERO", "CAM_ZERO_YAW"),
    ):
        if sOld.lower() in setExist and sNew.lower() not in setExist:
            conn.execute(text(
                "ALTER TABLE `ROBOT` CHANGE COLUMN `{}` `{}` DOUBLE NULL "
                "COMMENT '{}'".format(
                    sOld, sNew,
                    {"CAM_ZERO_FOCUS": "摄像头焦距0位",
                     "CAM_ZERO_PITCH": "摄像头俯仰0位",
                     "CAM_ZERO_YAW": "摄像头航向0位"}[sNew],
                ),
            ))
            setExist.discard(sOld.lower())
            setExist.add(sNew.lower())
            Log.Write("MySQL: renamed ROBOT.{} -> {}".format(sOld, sNew), "info")


def _UpgradeRobotMileageRuntimeColumns(conn, lColumns):
    """ROBOT.MILEAGE_MM / RUNTIME_SEC 升级为 BIGINT(20)。"""
    dictWant = {
        "MILEAGE_MM": "累计里程(mm)",
        "RUNTIME_SEC": "累计运行时间(秒)",
    }
    for oCol in lColumns:
        sName = str(oCol.get("name") or "")
        if sName not in dictWant:
            continue
        sType = str(oCol.get("type") or "").lower()
        if "bigint" in sType:
            continue
        conn.execute(text(
            "ALTER TABLE `ROBOT` MODIFY COLUMN `{}` BIGINT(20) NULL COMMENT '{}'".format(
                sName, dictWant[sName],
            )
        ))
        Log.Write("MySQL: upgraded ROBOT.{} to BIGINT(20)".format(sName), "info")


def _SyncMissingColumns():
    """为已存在表补齐缺失字段（不删改已有列）。"""
    oInsp = inspect(engine)
    with engine.begin() as conn:
        for oTable in Base.metadata.sorted_tables:
            sTbl = oTable.name
            if not oInsp.has_table(sTbl):
                continue
            lColumns = oInsp.get_columns(sTbl)
            setExist = {c["name"].lower() for c in lColumns}
            if sTbl == "ROBOT":
                _RenameRobotCamZeroColumns(conn, setExist)
                _UpgradeRobotMileageRuntimeColumns(conn, lColumns)
            for oCol in oTable.columns:
                if oCol.name.lower() in setExist:
                    continue
                sDdl = "ALTER TABLE `{}` ADD COLUMN {}".format(
                    sTbl.replace("`", ""),
                    str(CreateColumn(oCol).compile(dialect=engine.dialect)),
                )
                conn.execute(text(sDdl))
                Log.Write("MySQL: added column {}.{}".format(sTbl, oCol.name), "info")
            oInsp = inspect(engine)


def _SeedDefaultParameters():
    """写入充电相关 PARAMETER 默认值（仅缺失时插入）。"""
    nAdded = 0
    for dictRow in _DEFAULT_PARAMETERS:
        sName = dictRow.get("NAME")
        if not sName:
            continue
        if PARAMETER().GetByField("NAME", sName) is not None:
            continue
        PARAMETER().Insert(dict(dictRow))
        nAdded += 1
    if nAdded:
        Log.Write("MySQL: seeded {} PARAMETER row(s)".format(nAdded), "info")
    # 充电站点由地图自动识别，移除历史「充电站点ID」参数
    try:
        oOld = PARAMETER().GetByField("NAME", "CHARGE_STATION_ID")
        if oOld is not None:
            nId = int(getattr(oOld, "ID", 0) or 0)
            if nId > 0 and PARAMETER().Delete(nId):
                Log.Write("MySQL: removed PARAMETER CHARGE_STATION_ID", "info")
    except Exception as e:
        Log.Write("MySQL: remove CHARGE_STATION_ID failed: {}".format(e), "warning")


def _Md5Password(sPassword):
    return hashlib.md5(str(sPassword or "").encode("utf-8")).hexdigest().lower()


def _SeedDefaultAdminUser():
    """首次初始化时写入默认管理员（ID/姓名/密码来自 Config.yaml）。"""
    Config.UpdateConfig()
    nAdminId = int(getattr(Config, "ADMIN_USER_ID", 0) or 0)
    sAdminName = str(getattr(Config, "ADMIN_NAME", "") or "").strip()
    sAdminPwd = str(getattr(Config, "ADMIN_PASSWARD", "") or "")
    if nAdminId <= 0 or not sAdminName:
        return

    sPwdHash = _Md5Password(sAdminPwd)
    oUser = USER().GetById(nAdminId)
    if oUser is None:
        USER().Insert([{
            "ID": nAdminId,
            "NAME": sAdminName,
            "NUMBER": "",
            "MOBILE": "",
            "PASSWORD": sPwdHash,
            "JSON_ROLE": ["管理员"],
        }])
        Log.Write("MySQL: seeded admin user ID={}".format(nAdminId), "info")
        return

    if getattr(oUser, "DELETE_TIMESTAMP", None) is not None:
        USER().Update([{
            "ID": nAdminId,
            "NAME": sAdminName,
            "PASSWORD": sPwdHash,
            "DELETE_TIMESTAMP": None,
        }])
        Log.Write("MySQL: restored admin user ID={}".format(nAdminId), "info")


def _SeedDefaultTests():
    """写入默认任务项类型：导航、拍照、测温、识别、声纹。"""
    lDefaults = (
        {"NAME": "导航", "TYPE": "NAV", "VALUE": "0", "JSON_CONFIG": {}},
        {
            "NAME": "拍照",
            "TYPE": "PHOTO",
            "VALUE": "0",
            "JSON_CONFIG": {"FOCUS": 0, "PITCH": 0, "YAW": 0},
        },
        {
            "NAME": "声纹",
            "TYPE": "VOICE",
            "VALUE": "0",
            "JSON_CONFIG": {
                "DETECT_MODE": 1,
                "VOICE_THRESHOLD": 0,
                "FOCUS": 0,
                "FOCUS_VIS": 0,
                "FOCUS_IR": 0,
                "PITCH": 0,
                "YAW": 0,
            },
        },
        {
            "NAME": "测温",
            "TYPE": "TEMP",
            "VALUE": "0",
            "JSON_CONFIG": {
                "FOCUS": 0,
                "PITCH": 0,
                "YAW": 0,
                "CONFIG_WARN_COMMON": {
                    "SIGN": "in",
                    "VALUE": 10,
                    "VALUE_MAX": 80,
                    "VALUE_MIN": 40,
                },
                "CONFIG_WARN_DANGER": {
                    "SIGN": ">",
                    "VALUE": 80,
                    "VALUE_MAX": 120,
                    "VALUE_MIN": 80,
                },
            },
        },
        {
            "NAME": "识别",
            "TYPE": "RECOG",
            "VALUE": "0",
            "JSON_CONFIG": {
                "FOCUS": 0,
                "PITCH": 0,
                "YAW": 0,
                "CONFIG_WARN_COMMON": {
                    "SIGN": "in",
                    "VALUE": 10,
                    "VALUE_MAX": 80,
                    "VALUE_MIN": 40,
                },
                "CONFIG_WARN_DANGER": {
                    "SIGN": ">",
                    "VALUE": 80,
                    "VALUE_MAX": 120,
                    "VALUE_MIN": 80,
                },
            },
        },
    )
    nAdded = 0
    for dictRow in lDefaults:
        sType = dictRow.get("TYPE")
        if not sType:
            continue
        if TEST().GetByField("TYPE", sType) is not None:
            continue
        TEST().Insert(dict(dictRow))
        nAdded += 1
    if nAdded:
        Log.Write("MySQL: seeded {} TEST row(s)".format(nAdded), "info")


def EnsureDatabaseReady():
    """
    启动时自动初始化数据库：
    1. 创建库
    2. 创建表
    3. 补齐缺失列
    4. 写入默认 PARAMETER
    5. 写入默认管理员 USER
    6. 写入默认任务项 TEST
    """
    if not _DatabaseAutoInitEnabled():
        Log.Write("MySQL: auto init disabled (DATABASE_AUTO_INIT=0)", "info")
        return True
    try:
        _EnsureDatabaseExists()
        _EnsureTables()
        _SyncMissingColumns()
        _SeedDefaultParameters()
        _SeedDefaultAdminUser()
        _SeedDefaultTests()
        return True
    except Exception as e:
        Log.Write("MySQL: EnsureDatabaseReady failed: {}".format(e), "error")
        return False