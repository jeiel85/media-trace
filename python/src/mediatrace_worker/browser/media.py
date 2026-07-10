from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from mediatrace_worker.analyzers.contracts import AnalyzerEvidence

_MEDIA_OBSERVATION_SCRIPT = """
(() => {
  if (window.__mt_media_observed) return;
  window.__mt_media_observed = true;
  window.__mt_media_events = [];

  function report(tag, detail) {
    window.__mt_media_events.push({ts: Date.now(), tag: tag, detail: detail});
  }

  function observeMedia(el) {
    if (el.__mt_observed) return;
    el.__mt_observed = true;

    el.addEventListener('canplay', function() {
      report('canplay', {
        currentSrc: el.currentSrc || '',
        duration: el.duration,
        videoWidth: el.videoWidth || 0,
        videoHeight: el.videoHeight || 0,
        readyState: el.readyState,
      });
    });

    el.addEventListener('playing', function() {
      report('playing', {
        currentSrc: el.currentSrc || '',
        duration: el.duration,
        paused: el.paused,
      });
    });

    el.addEventListener('waiting', function() {
      report('waiting', {currentSrc: el.currentSrc || ''});
    });

    el.addEventListener('error', function() {
      var err = el.error;
      report('error', {
        currentSrc: el.currentSrc || '',
        errorCode: err ? err.code : -1,
        errorMessage: err ? err.message : '',
      });
    });

    el.addEventListener('encrypted', function(e) {
      report('encrypted', {
        currentSrc: el.currentSrc || '',
        initDataType: e.initDataType || '',
        encrypted: true,
      });
    });

    el.addEventListener('needkey', function(e) {
      report('needkey', {
        currentSrc: el.currentSrc || '',
        initDataType: e.initDataType || '',
      });
    });
  }

  document.querySelectorAll('video, audio').forEach(observeMedia);

  var observer = new MutationObserver(function(mutations) {
    mutations.forEach(function(m) {
      m.addedNodes.forEach(function(node) {
        if (node.nodeType === 1) {
          if (node.tagName === 'VIDEO' || node.tagName === 'AUDIO') {
            observeMedia(node);
          }
          node.querySelectorAll && node.querySelectorAll('video, audio').forEach(observeMedia);
        }
      });
    });
  });
  // add_init_script() runs at document-start, before HTML parsing begins, so
  // document.documentElement (the future <html> node) does not exist yet - observing
  // it directly (or waiting for DOMContentLoaded before observing) would either throw
  // immediately or miss any media event a page's own inline script fires synchronously
  // during the same parse pass, before DOMContentLoaded fires. The Document node itself
  // always exists, and observing it catches every element the parser inserts - <html>,
  // <video>, everything - as parsing progresses, with no timing gap.
  observer.observe(document, {childList: true, subtree: true});
})();
"""

_EME_CHECK_SCRIPT = """
(() => {
  return {
    hasMediaKeys: typeof MediaKeys !== 'undefined',
    hasMediaKeySystemAccess: typeof MediaKeySystemAccess !== 'undefined',
    hasWebKitKeys: typeof WebKitMediaKeys !== 'undefined',
    hasMSMediaKeys: typeof MSMediaKeys !== 'undefined',
  };
})();
"""


@dataclass
class MediaDetector:
    page: Any = field(default=None, repr=False)
    _evidence: list[AnalyzerEvidence] = field(
        default_factory=lambda: list[AnalyzerEvidence](), repr=False
    )
    _injected: bool = field(default=False, repr=False)

    async def inject(self, page: Any) -> None:
        self.page = page
        if not self._injected:
            await page.add_init_script(_MEDIA_OBSERVATION_SCRIPT)
            self._injected = True

    async def collect_events(self) -> list[AnalyzerEvidence]:
        """Delta evidence: DOM media/protection events observed since the last call.

        Safe to call on every poll interval - the underlying page-side event buffer
        is drained on each call, so nothing is double-reported and nothing silently
        accumulates unbounded on the page itself.
        """
        if self.page is None:
            return []
        evidence: list[AnalyzerEvidence] = []

        events = await self.page.evaluate("window.__mt_media_events || []")
        for event in events:
            tag = event.get("tag", "")
            detail = event.get("detail", {})
            if tag in ("encrypted", "needkey"):
                evidence.append(
                    AnalyzerEvidence(
                        engine="browser",
                        kind="protection.signal",
                        fields={
                            "protectionStatus": "EncryptedMediaEventObserved",
                            "domEvent": tag,
                            **detail,
                        },
                    )
                )
            else:
                evidence.append(
                    AnalyzerEvidence(
                        engine="browser",
                        kind=f"media.{tag}",
                        fields=detail,
                    )
                )

        await self.page.evaluate("window.__mt_media_events = []")
        return evidence

    async def snapshot_elements(self) -> list[AnalyzerEvidence]:
        """Current-state evidence: EME API availability and live media element state.

        NOT delta - every call re-reports the page's current state in full. Call this
        once when a fresh snapshot is wanted (end of a polling window, or an explicit
        rescan), not on every poll interval, or evidence output grows unbounded with
        near-duplicate readings.
        """
        if self.page is None:
            return []
        evidence: list[AnalyzerEvidence] = []

        eme_info = await self._check_eme()
        if eme_info.get("hasMediaKeys") or eme_info.get("hasMediaKeySystemAccess"):
            evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="protection.signal",
                    fields={"protectionStatus": "EmeApiObserved", **eme_info},
                )
            )

        evidence.extend(await self._scan_media_elements())
        return evidence

    async def collect(self) -> list[AnalyzerEvidence]:
        """One-shot convenience: delta events plus a fresh current-state snapshot.

        Intended for a single on-demand collection (e.g. a user-triggered rescan),
        not for repeated polling - see collect_events()/snapshot_elements() for that.
        """
        if self.page is None:
            return []
        evidence = [*await self.collect_events(), *await self.snapshot_elements()]
        self._evidence = evidence
        return list(evidence)

    async def detach(self) -> None:
        self.page = None
        self._injected = False
        self._evidence.clear()

    async def _check_eme(self) -> dict[str, Any]:
        try:
            return await self.page.evaluate(_EME_CHECK_SCRIPT)
        except Exception:
            return {
                "hasMediaKeys": False,
                "hasMediaKeySystemAccess": False,
                "hasWebKitKeys": False,
                "hasMSMediaKeys": False,
            }

    async def _scan_media_elements(self) -> list[AnalyzerEvidence]:
        script = """
        (() => {
          var result = [];
          document.querySelectorAll('video, audio').forEach(function(el) {
            var sources = [];
            el.querySelectorAll('source').forEach(function(s) {
              sources.push({src: s.src || '', type: s.type || ''});
            });
            result.push({
              tagName: el.tagName.toLowerCase(),
              currentSrc: el.currentSrc || '',
              duration: el.duration || 0,
              videoWidth: el.videoWidth || 0,
              videoHeight: el.videoHeight || 0,
              readyState: el.readyState || 0,
              paused: el.paused,
              sources: sources,
            });
          });
          return result;
        })();
        """
        try:
            elements = await self.page.evaluate(script)
        except Exception:
            return []

        evidence: list[AnalyzerEvidence] = []
        for el in elements:
            evidence.append(
                AnalyzerEvidence(
                    engine="browser",
                    kind="media.element",
                    fields=el,
                )
            )
        return evidence
