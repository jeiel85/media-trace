namespace MediaTrace.Domain.Enums;

public enum EvidenceKind
{
    ResponseMime,
    UrlExtension,
    CurrentSrcMatch,
    MasterPlaylistVariants,
    DurationExceedsThreshold,
    AdDomainRuleMatch,
    TinyMediaSize,
    HlsMasterPlaylist,
    DashMpdManifest,
    StreamManifestDetected,
    BrowserNetworkIntercept,
    PageScriptAnalysis,
    EmeApiCallDetected,
    EncryptedMediaEvent,
    LicenseRequest,
    MediaElementAttributes,
    IframeEmbeddedMedia,
    ServiceWorkerIntercept
}
