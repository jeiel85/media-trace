namespace MediaTrace.Domain.Enums;

public enum ProtectionStatus
{
    None,
    SuspectedEncrypted,
    HlsKeyDeclared,
    DashContentProtection,
    EmeApiObserved,
    EncryptedMediaEventObserved,
    LicenseRequestObserved,
    UnknownProtected
}
