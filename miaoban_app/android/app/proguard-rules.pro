# 通用保留：native 方法声明不能被重命名或移除（flutter_webrtc 等 JNI 调用）。
-keepclasseswithmembernames,includedescriptorclasses class * {
    native <methods>;
}

# 保留运行期可能抛出的异常信息，便于在真机日志中定位初始化失败原因。
-keepattributes Signature,Exceptions,InnerClasses,EnclosingMethod
