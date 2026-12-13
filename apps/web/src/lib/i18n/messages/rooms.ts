import type { LocaleMessages } from "../types";

export type RoomsMessageKey =
  // LiveTranscriptFeed
  | "feed.emptyIdle"
  | "feed.emptyActive"
  | "feed.emptyPaused"
  | "feed.emptyEnded"
  | "feed.sourceTitle"
  | "feed.receiving"
  | "feed.sourceAria"
  | "feed.segmentFinal"
  | "feed.segmentPartial"
  | "feed.segmentBackfill"
  | "feed.targetTitle"
  | "feed.targetLangsAria"
  | "feed.viewTargetOnly"
  | "feed.viewBilingual"
  | "feed.targetAria"
  | "feed.translating"
  // RoomShareQrModal
  | "qr.loadError"
  | "qr.downloadError"
  | "qr.title"
  | "qr.closeAria"
  | "qr.imgAlt"
  | "qr.unavailable"
  | "qr.joinCodeHeading"
  | "qr.passcodeHint"
  | "qr.joinUrlLabel"
  | "qr.copied"
  | "qr.copy"
  | "qr.downloadPng"
  | "qr.done"
  // RoomConfigDrawer
  | "config.targetLangsLabel"
  | "config.saveLanguages"
  | "config.downloadLabel"
  | "config.downloadEnabled"
  | "config.downloadLocked"
  | "config.langVi"
  // QuickTopupModal
  | "topup.loadError"
  | "topup.invalidUrl"
  | "topup.checkoutError"
  | "topup.title"
  | "topup.subtitle"
  | "topup.closeAria"
  | "topup.loading"
  | "topup.bonusBadge"
  | "topup.receivePrefix"
  | "topup.topupNow"
  // HostMicPanel
  | "mic.reconnecting"
  | "mic.lostAudioTitle"
  | "mic.lostAudioOfflineHint"
  | "mic.lostAudioErrorHint"
  | "mic.retryNow"
  | "mic.reconnect"
  | "mic.reconnectingWithDuration"
  | "mic.bufferProgress"
  | "mic.bufferNearFull"
  | "mic.lostAudioWarning"
  | "mic.pauseRoomButton"
  | "mic.pauseRoomError"
  | "mic.backfillToast"
  | "mic.backfillDoneToast"
  | "mic.backlogDiscardedEnded"
  | "mic.wsConnectionError"
  | "mic.wsClosed"
  | "mic.roomNotActiveClosed"
  | "mic.ingestSuperseded"
  | "mic.protocolError"
  | "mic.noTabSupport"
  | "mic.noMicSupport"
  | "mic.noWebAudioSupport"
  | "mic.noTabAudioTrack"
  | "mic.noWorkletSupport"
  | "mic.labelTab"
  | "mic.labelMic"
  | "mic.accessErrorWithReason"
  | "mic.accessErrorGeneric"
  | "mic.captureEnded"
  | "mic.audioContextInterrupted"
  | "mic.sessionExpired"
  | "mic.sourceGroupAria"
  | "mic.sourceMic"
  | "mic.sourceTab"
  | "mic.toolbarStopTab"
  | "mic.toolbarStopMic"
  | "mic.toolbarCheckTabIdle"
  | "mic.toolbarStartTab"
  | "mic.toolbarCheckMicIdle"
  | "mic.toolbarStartMic"
  | "mic.vadOffShort"
  | "mic.levelTitle"
  | "mic.cardTitle"
  | "mic.cardSubtitleIdle"
  | "mic.cardSubtitleActive"
  | "mic.cardSubtitleOther"
  | "mic.cardStopTab"
  | "mic.cardStopMic"
  | "mic.cardCheckTabIdle"
  | "mic.cardStartTab"
  | "mic.cardCheckMicIdle"
  | "mic.cardStartMic"
  | "mic.vadStatusLabel"
  | "mic.vadMicOff"
  | "mic.vadSpeaking"
  | "mic.vadSilence"
  | "mic.ingestConnectionLabel"
  | "mic.ackAndBufferLabel"
  // GuestRoomJoinPage (/r/[roomCode])
  | "guest.invalidRoomCode"
  | "guest.checkRoomError"
  | "guest.roomEndedByHost"
  | "guest.joinError"
  | "guest.connectedStatusPrefix"
  | "guest.statusConnecting"
  | "guest.statusReconnecting"
  | "guest.statusOffline"
  | "guest.speakerReconnecting"
  | "guest.roomPaused"
  | "guest.roomPausedSpeakerOffline"
  | "guest.statusError"
  | "guest.retryNow"
  | "guest.reconnect"
  | "guest.wsTempError"
  | "guest.wsErrorFallback"
  | "guest.wsSessionExpired"
  | "guest.wsForbidden"
  | "guest.wsRoomNotFound"
  | "guest.wsRoomEnded"
  | "guest.wsTooManyConnections"
  | "guest.wsClosedGeneric"
  | "guest.channelLabel"
  | "guest.listeningLabel"
  | "guest.listenersUnit"
  | "guest.ttsTitleSupported"
  | "guest.ttsTitleUnsupported"
  | "guest.ttsOn"
  | "guest.ttsOff"
  | "guest.consentBanner"
  | "guest.listenerViewEyebrow"
  | "guest.joinRoomTitleFallback"
  | "guest.checkingRoom"
  | "guest.roomCodeLabel"
  | "guest.displayNameLabel"
  | "guest.displayNamePlaceholder"
  | "guest.passcodeLabel"
  | "guest.passcodePlaceholder"
  | "guest.preferredLangLabel"
  | "guest.langOptionTts"
  | "guest.langOptionSubtitleOnly"
  | "guest.roomFullBtn"
  | "guest.joinNowBtn"
  // HostRoomControlPage (/dashboard/rooms/[roomId])
  | "studio.actionStart"
  | "studio.actionPause"
  | "studio.actionResume"
  | "studio.loadError"
  | "studio.stateTransitionSuccess"
  | "studio.stateTransitionError"
  | "studio.saveLangsSuccess"
  | "studio.saveLangsError"
  | "studio.downloadEnabledSuccess"
  | "studio.downloadDisabledSuccess"
  | "studio.downloadPermissionError"
  | "studio.loadingRoom"
  | "studio.roomNotFound"
  | "studio.backToDashboard"
  | "studio.configLockedBadge"
  | "studio.listenersUnit"
  | "studio.modeDuplex"
  | "studio.modeBroadcast"
  | "studio.perMinuteSuffix"
  | "studio.usedCreditsPrefix"
  | "studio.sidebarSession"
  | "studio.sidebarAudio"
  | "studio.sidebarTelemetry"
  | "studio.sidebarConfig"
  | "studio.sidebarShare"
  | "studio.sidebarShareQr"
  | "studio.listenersLabel"
  | "studio.burnRateLabel"
  | "studio.walletLabel"
  | "studio.endRoomButton"
  | "studio.lowBalanceWarning"
  | "studio.quickTopupButton"
  | "studio.degradationFallback"
  | "studio.goToBillingButton"
  // Transcript history, download and delete (SCR-05, FR-406, FR-107)
  | "transcript.openHistory"
  | "transcript.historyTitle"
  | "transcript.backToRoom"
  | "transcript.metaEnded"
  | "transcript.metaDuration"
  | "transcript.metaCredits"
  | "transcript.statusLabel"
  | "transcript.status.NONE"
  | "transcript.status.PENDING"
  | "transcript.status.READY"
  | "transcript.status.FAILED"
  | "transcript.status.DELETED"
  | "transcript.hint.NONE"
  | "transcript.hint.PENDING"
  | "transcript.hint.FAILED"
  | "transcript.hint.DELETED"
  | "transcript.refreshButton"
  | "transcript.fullTitle"
  | "transcript.langLabel"
  | "transcript.searchPlaceholder"
  | "transcript.searchAria"
  | "transcript.loading"
  | "transcript.loadError"
  | "transcript.empty"
  | "transcript.noMatch"
  | "transcript.downloadTitle"
  | "transcript.subtitleLangLabel"
  | "transcript.downloadAria"
  | "transcript.downloadError"
  | "transcript.formatLockedAria"
  | "transcript.formatLockedHint"
  | "transcript.deleteButton"
  | "transcript.deleteTitle"
  | "transcript.deleteDesc"
  | "transcript.deleteConfirm"
  | "transcript.deleteCancel"
  | "transcript.deleteError"
  | "transcript.deleteSuccess"
  | "history.tab.transcript"
  | "history.tab.summary"
  | "history.tab.analytics"
  | "analytics.loading"
  | "analytics.loadError"
  | "analytics.retry"
  | "analytics.kpiPeak"
  | "analytics.kpiAvg"
  | "analytics.kpiDuration"
  | "analytics.kpiCredits"
  | "analytics.exportCsv"
  | "analytics.exportPdf"
  | "analytics.exportError"
  | "analytics.exportLockedHint"
  | "analytics.upgradeTitle"
  | "analytics.upgradeDesc"
  | "analytics.upgradeButton"
  | "analytics.timelineTitle"
  | "analytics.timelineEmpty"
  | "analytics.timelineAria"
  | "analytics.languagesTitle"
  | "analytics.languagesEmpty"
  | "analytics.listenerMinutes"
  | "analytics.creditsTitle"
  | "analytics.creditSessionTime"
  | "analytics.creditSessionTimeNote"
  | "analytics.creditStt"
  | "analytics.creditMt"
  | "analytics.creditTts"
  | "analytics.creditListeners"
  | "analytics.bucketsTitle"
  | "analytics.bucketPromo"
  | "analytics.bucketPlan"
  | "analytics.bucketTopup"
  | "analytics.intervalsTitle"
  | "analytics.intervalsEmpty"
  | "analytics.colDuration"
  | "analytics.colListenerSec"
  | "analytics.colChars"
  | "analytics.colDeducted"
  | "summary.title"
  | "summary.generateButton"
  | "summary.generating"
  | "summary.upgradeHint"
  | "summary.upgradeLink"
  | "summary.waitingTranscript"
  | "summary.failedHint"
  | "summary.deletedHint"
  | "summary.loadError"
  | "summary.generateError"
  | "summary.langLabel"
  | "summary.downloadMd"
  | "summary.overviewTitle"
  | "summary.takeawaysTitle"
  | "summary.actionItemsTitle"
  | "summary.jumpAria"
  | "share.openButton"
  | "share.dialogTitle"
  | "share.dialogDesc"
  | "share.closeAria"
  | "share.expiryLabel"
  | "share.expiry1d"
  | "share.expiry7d"
  | "share.expiry30d"
  | "share.expiryTranscript"
  | "share.includeSummary"
  | "share.allowDownload"
  | "share.allowDownloadLocked"
  | "share.createButton"
  | "share.creating"
  | "share.createError"
  | "share.createdUrlLabel"
  | "share.copyUrl"
  | "share.copiedUrl"
  | "share.listTitle"
  | "share.listLoading"
  | "share.listEmpty"
  | "share.listError"
  | "share.tokenHintPrefix"
  | "share.accessCount"
  | "share.lastAccessed"
  | "share.neverAccessed"
  | "share.expiresAt"
  | "share.statusActive"
  | "share.statusRevoked"
  | "share.statusExpired"
  | "share.revokeButton"
  | "share.revokeError"
  | "share.pageLoading"
  | "share.pageNotFoundTitle"
  | "share.pageNotFoundDesc"
  | "share.pageRateLimitedTitle"
  | "share.pageRetryButton"
  | "share.pageLoadError"
  | "share.pageBadge"
  | "share.pageExpires"
  | "share.pagePrivacyBanner"
  | "share.pagePendingNotice";

export const roomsMessages: LocaleMessages<RoomsMessageKey> = {
  vi: {
    "feed.emptyIdle": "Phòng đang ở sảnh chờ. Phụ đề sẽ xuất hiện sau khi Host bấm bắt đầu.",
    "feed.emptyActive": "Đang lắng nghe giọng nói...",
    "feed.emptyPaused": "Phiên đang tạm dừng.",
    "feed.emptyEnded": "Phiên đã kết thúc.",
    "feed.sourceTitle": "Ngôn ngữ gốc (Source)",
    "feed.receiving": "● Đang nhận",
    "feed.sourceAria": "Phụ đề ngôn ngữ gốc",
    "feed.segmentFinal": "Đã chốt",
    "feed.segmentPartial": "Đang nói...",
    "feed.segmentBackfill": "bổ sung",
    "feed.targetTitle": "Bản dịch (Target)",
    "feed.targetLangsAria": "Ngôn ngữ dịch",
    "feed.viewTargetOnly": "Chỉ bản dịch",
    "feed.viewBilingual": "Song ngữ",
    "feed.targetAria": "Phụ đề bản dịch",
    "feed.translating": "Đang dịch...",

    "qr.loadError": "Không thể tải mã QR lúc này. Bạn vẫn có thể chia sẻ đường dẫn bên dưới.",
    "qr.downloadError": "Không thể tải xuống mã QR PNG lúc này. Vui lòng thử lại.",
    "qr.title": "Chia sẻ phòng dịch",
    "qr.closeAria": "Đóng hộp thoại chia sẻ phòng",
    "qr.imgAlt": "Mã QR tham gia phòng {roomCode}",
    "qr.unavailable": "Không có mã QR",
    "qr.joinCodeHeading": "Mã tham gia phòng",
    "qr.passcodeHint": "Phòng có bảo vệ bằng mật khẩu — hãy gửi kèm mật khẩu cho người nghe.",
    "qr.joinUrlLabel": "Đường dẫn tham gia nhanh",
    "qr.copied": "Đã chép",
    "qr.copy": "Sao chép",
    "qr.downloadPng": "Tải QR PNG",
    "qr.done": "Hoàn tất",

    "config.targetLangsLabel": "Ngôn ngữ đích ({sourceLang}):",
    "config.saveLanguages": "Lưu ngôn ngữ đích",
    "config.downloadLabel": "Tải biên bản (Business+):",
    "config.downloadEnabled": "Đang cho phép tải",
    "config.downloadLocked": "Đang khóa tải",
    "config.langVi": "Tiếng Việt",

    "topup.loadError": "Không thể tải danh sách gói Credit.",
    "topup.invalidUrl": "Liên kết thanh toán không hợp lệ. Vui lòng thử lại hoặc liên hệ hỗ trợ.",
    "topup.checkoutError": "Không thể khởi tạo thanh toán nạp nhanh.",
    "topup.title": "Nạp nhanh Credit ngay trong phiên",
    "topup.subtitle": "Thanh toán mở ở tab mới, phiên dịch trực tiếp và Micro vẫn giữ nguyên.",
    "topup.closeAria": "Đóng hộp thoại nạp nhanh",
    "topup.loading": "Đang tải các gói nạp nhanh...",
    "topup.bonusBadge": "+{bonusPct}% Bonus",
    "topup.receivePrefix": "Nhận",
    "topup.topupNow": "Nạp ngay",

    "mic.reconnecting": "Đang kết nối lại luồng âm thanh…",
    "mic.lostAudioTitle": "Mất kết nối âm thanh",
    "mic.lostAudioOfflineHint": "Hệ thống vẫn tự thử lại mỗi 15 giây.",
    "mic.lostAudioErrorHint": "Luồng âm thanh đã dừng, bấm để kết nối lại.",
    "mic.retryNow": "Thử lại ngay",
    "mic.reconnect": "Kết nối lại",
    "mic.reconnectingWithDuration": "Đang kết nối lại... Đã ghi tạm {seconds}s.",
    "mic.bufferProgress": "Đã ghi tạm {seconds}s / {maxSeconds}s",
    "mic.bufferNearFull": "Bộ đệm sắp đầy, audio cũ nhất sẽ bị ghi đè nếu tiếp tục mất mạng.",
    "mic.lostAudioWarning":
      "Âm thanh từ {fromTime} đến {toTime} không thể đưa vào biên bản.",
    "mic.pauseRoomButton": "Tạm dừng phòng",
    "mic.pauseRoomError": "Không thể tạm dừng phòng. Kiểm tra mạng và thử lại.",
    "mic.backfillToast": "Đang đồng bộ {seconds}s audio bị gián đoạn...",
    "mic.backfillDoneToast": "Đã đồng bộ xong toàn bộ audio bị gián đoạn.",
    "mic.backlogDiscardedEnded": "Phòng đã kết thúc nên audio chưa gửi đã bị hủy.",
    "mic.wsConnectionError": "Lỗi kết nối WebSocket truyền âm thanh.",
    "mic.wsClosed": "Kết nối âm thanh bị đóng ({code}).",
    "mic.roomNotActiveClosed": "Phòng không còn hoạt động nên luồng âm thanh đã dừng.",
    "mic.ingestSuperseded":
      "Micro của phòng đã được mở ở một kết nối khác (tab hoặc thiết bị khác). Kết nối này đã dừng.",
    "mic.protocolError": "Lỗi giao thức truyền âm thanh.",
    "mic.noTabSupport": "Trình duyệt không hỗ trợ chia sẻ âm thanh từ Tab.",
    "mic.noMicSupport": "Trình duyệt không hỗ trợ thu âm từ Microphone.",
    "mic.noWebAudioSupport": "Trình duyệt không hỗ trợ Web Audio API.",
    "mic.noTabAudioTrack": "Tab được chọn chưa bật chia sẻ âm thanh (hãy chọn 'Share tab audio').",
    "mic.noWorkletSupport": "Trình duyệt không hỗ trợ AudioWorklet để thu âm PCM 16kHz.",
    "mic.labelTab": "Tab trình duyệt",
    "mic.labelMic": "Microphone",
    "mic.accessErrorWithReason": "Không thể truy cập {label}: {reason}",
    "mic.accessErrorGeneric": "Không thể truy cập {label}. Vui lòng kiểm tra quyền trình duyệt.",
    "mic.captureEnded": "Nguồn âm thanh đã ngắt kết nối hoặc bị thu hồi quyền. Vui lòng kiểm tra và bật lại.",
    "mic.audioContextInterrupted": "Trình duyệt đã tạm dừng luồng thu âm. Vui lòng bật lại nguồn thu âm.",
    "mic.sessionExpired": "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
    "mic.sourceGroupAria": "Nguồn âm thanh đầu vào",
    "mic.sourceMic": "Micro",
    "mic.sourceTab": "Tab trình duyệt",
    "mic.toolbarStopTab": "Dừng Tab",
    "mic.toolbarStopMic": "Tắt Micro",
    "mic.toolbarCheckTabIdle": "Thử âm Tab (0 Cr)",
    "mic.toolbarStartTab": "Thu âm Tab",
    "mic.toolbarCheckMicIdle": "Kiểm tra Micro (0 Cr)",
    "mic.toolbarStartMic": "Bật Micro",
    "mic.vadOffShort": "Tắt",
    "mic.levelTitle": "Mức âm lượng",
    "mic.cardTitle": "Thu âm Microphone & Luồng WebSocket PCM 16kHz",
    "mic.cardSubtitleIdle":
      "Chế độ Lobby Mic Check cục bộ (0 Cr) — kiểm tra micro & đèn VAD trước khi bấm START.",
    "mic.cardSubtitleActive":
      "Đang sẵn sàng truyền khung âm thanh nhị phân 100ms kèm Ring Buffer 5s lên hệ thống.",
    "mic.cardSubtitleOther":
      "Luồng truyền âm thanh tạm ngắt khi phòng không ở trạng thái ACTIVE.",
    "mic.cardStopTab": "Dừng chia sẻ Tab",
    "mic.cardStopMic": "Tắt Microphone",
    "mic.cardCheckTabIdle": "Kiểm tra âm Tab (0 Cr)",
    "mic.cardStartTab": "Thu âm Tab trình duyệt",
    "mic.cardCheckMicIdle": "Kiểm tra Micro (0 Cr)",
    "mic.cardStartMic": "Bật Micro & Truyền âm thanh",
    "mic.vadStatusLabel": "Trạng thái VAD",
    "mic.vadMicOff": "Micro tắt",
    "mic.vadSpeaking": "Đang nói (VAD=1)",
    "mic.vadSilence": "Im lặng (VAD=0)",
    "mic.ingestConnectionLabel": "Kết nối Audio Ingest",
    "mic.ackAndBufferLabel": "Đồng bộ ACK & Ring Buffer 5s",

    "guest.invalidRoomCode": "Mã phòng không hợp lệ.",
    "guest.checkRoomError": "Không tìm thấy phòng dịch hoặc phòng đã kết thúc.",
    "guest.roomEndedByHost": "Phòng dịch đã kết thúc bởi Host.",
    "guest.joinError": "Không thể tham gia phòng lúc này.",
    "guest.connectedStatusPrefix": "Đã kết nối vào phòng #{roomCode} ·",
    "guest.statusConnecting": "Đang kết nối vào phòng #{roomCode}…",
    "guest.statusReconnecting": "Đang kết nối lại phòng #{roomCode}…",
    "guest.statusOffline": "Mất kết nối phòng #{roomCode} · Tự thử lại mỗi 15 giây",
    "guest.speakerReconnecting":
      "Diễn giả hiện chưa kết nối. Phụ đề sẽ tiếp tục khi Diễn giả kết nối lại.",
    "guest.roomPaused": "Phòng đang tạm dừng. Phụ đề sẽ tiếp tục khi Host bắt đầu lại.",
    "guest.roomPausedSpeakerOffline":
      "Phòng đã tự tạm dừng vì Diễn giả mất kết nối quá 15 phút.",
    "guest.statusError": "Kết nối phụ đề đã dừng · Phòng #{roomCode}",
    "guest.retryNow": "Thử lại ngay",
    "guest.reconnect": "Kết nối lại",
    "guest.wsTempError": "Kết nối phụ đề trực tiếp gặp sự cố tạm thời.",
    "guest.wsErrorFallback": "Lỗi kết nối phụ đề trực tiếp.",
    "guest.wsSessionExpired": "Phiên nghe đã hết hạn. Vui lòng tham gia lại phòng.",
    "guest.wsForbidden": "Phiên nghe đã hết hạn hoặc không hợp lệ.",
    "guest.wsRoomNotFound": "Không tìm thấy phòng dịch.",
    "guest.wsRoomEnded": "Phòng dịch đã kết thúc.",
    "guest.wsTooManyConnections": "Bạn đang mở quá nhiều tab nghe cùng lúc. Hãy đóng bớt tab khác và thử lại.",
    "guest.wsClosedGeneric": "Kết nối phụ đề trực tiếp đã đóng ({code}).",
    "guest.channelLabel": "Kênh",
    "guest.listeningLabel": "Đang nghe:",
    "guest.listenersUnit": "người",
    "guest.ttsTitleSupported": "Bật hoặc tắt giọng đọc AI (Neural TTS)",
    "guest.ttsTitleUnsupported": "Gói hiện tại hoặc ngôn ngữ này chỉ hỗ trợ phụ đề văn bản",
    "guest.ttsOn": "Đang bật loa",
    "guest.ttsOff": "Đang tắt loa",
    "guest.consentBanner":
      "Phiên này đang được phiên dịch và có thể lưu biên bản tự động bằng AI theo chính sách quyền riêng tư.",
    "guest.listenerViewEyebrow": "VoiceBridge AI · Listener View",
    "guest.joinRoomTitleFallback": "Tham gia phòng #{roomCode}",
    "guest.checkingRoom": "Đang kiểm tra mã phòng...",
    "guest.roomCodeLabel": "Mã phòng:",
    "guest.displayNameLabel": "Tên hiển thị của bạn",
    "guest.displayNamePlaceholder": "VD: Minh Nguyễn",
    "guest.passcodeLabel": "Mật khẩu phòng",
    "guest.passcodePlaceholder": "Nhập mật khẩu do Host cung cấp",
    "guest.preferredLangLabel": "Ngôn ngữ muốn nghe",
    "guest.langOptionTts": "· Có giọng đọc AI (TTS)",
    "guest.langOptionSubtitleOnly": "· Chỉ phụ đề",
    "guest.roomFullBtn": "Phòng đã đạt sĩ số tối đa",
    "guest.joinNowBtn": "Tham gia phòng ngay",

    "studio.actionStart": "Bắt đầu phiên (START)",
    "studio.actionPause": "Tạm dừng (PAUSE)",
    "studio.actionResume": "Tiếp tục (RESUME)",
    "studio.loadError": "Không thể tải thông tin phòng dịch.",
    "studio.stateTransitionSuccess": "Trạng thái phòng đã chuyển sang {status}.",
    "studio.stateTransitionError": "Không thể chuyển trạng thái phòng.",
    "studio.saveLangsSuccess": "Đã lưu ngôn ngữ đích của phòng.",
    "studio.saveLangsError": "Không thể cập nhật ngôn ngữ đích.",
    "studio.downloadEnabledSuccess": "Đã bật quyền tải biên bản cho người nghe.",
    "studio.downloadDisabledSuccess": "Đã tắt quyền tải biên bản cho người nghe.",
    "studio.downloadPermissionError": "Không thể cập nhật quyền tải biên bản.",
    "studio.loadingRoom": "Đang tải phòng dịch...",
    "studio.roomNotFound": "Không tìm thấy phòng dịch.",
    "studio.backToDashboard": "Quay lại Dashboard",
    "studio.configLockedBadge": "Đã khóa sau khi bắt đầu",
    "studio.listenersUnit": "người nghe",
    "studio.modeDuplex": "1-on-1 Song công",
    "studio.modeBroadcast": "Broadcast",
    "studio.perMinuteSuffix": "/phút",
    "studio.usedCreditsPrefix": "Đã dùng:",
    "studio.sidebarSession": "Phiên",
    "studio.sidebarAudio": "Audio",
    "studio.sidebarTelemetry": "Telemetry",
    "studio.sidebarConfig": "Cấu hình",
    "studio.sidebarShare": "Chia sẻ",
    "studio.sidebarShareQr": "Mã QR",
    "studio.listenersLabel": "Người nghe",
    "studio.burnRateLabel": "Tốc độ",
    "studio.walletLabel": "Ví Credit",
    "studio.endRoomButton": "Kết thúc phòng",
    "studio.lowBalanceWarning":
      "Cảnh báo: Số dư Credit còn dưới 5 phút (~{minutes} phút). Nạp thêm để tránh gián đoạn.",
    "studio.quickTopupButton": "Nạp nhanh Credit",
    "studio.degradationFallback":
      "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản.",
    "studio.goToBillingButton": "Đi tới Ví & Thanh toán",
    "transcript.openHistory": "Xem biên bản và tải xuống",
    "transcript.historyTitle": "Lịch sử phiên dịch",
    "transcript.backToRoom": "Quay lại phòng",
    "transcript.metaEnded": "Kết thúc",
    "transcript.metaDuration": "Thời lượng",
    "transcript.metaCredits": "Credit đã dùng",
    "transcript.statusLabel": "Biên bản",
    "transcript.status.NONE": "Chưa có",
    "transcript.status.PENDING": "Đang xử lý",
    "transcript.status.READY": "Sẵn sàng",
    "transcript.status.FAILED": "Lưu thất bại",
    "transcript.status.DELETED": "Đã xoá",
    "transcript.hint.NONE": "Biên bản được tạo sau khi phòng kết thúc.",
    "transcript.hint.PENDING": "Biên bản đang được lưu, thường mất dưới một phút.",
    "transcript.hint.FAILED": "Không lưu được biên bản. Vui lòng liên hệ bộ phận hỗ trợ.",
    "transcript.hint.DELETED": "Biên bản đã bị xoá hoặc đã hết thời hạn lưu trữ của gói.",
    "transcript.refreshButton": "Kiểm tra lại",
    "transcript.fullTitle": "Biên bản đầy đủ",
    "transcript.langLabel": "Ngôn ngữ",
    "transcript.searchPlaceholder": "Tìm trong biên bản...",
    "transcript.searchAria": "Tìm kiếm trong biên bản",
    "transcript.loading": "Đang tải biên bản...",
    "transcript.loadError": "Không thể tải biên bản.",
    "transcript.empty": "Biên bản chưa có câu nào.",
    "transcript.noMatch": "Không có câu nào khớp với từ khoá.",
    "transcript.downloadTitle": "Tải biên bản",
    "transcript.subtitleLangLabel": "Ngôn ngữ phụ đề (SRT/VTT)",
    "transcript.downloadAria": "Tải biên bản định dạng {format}",
    "transcript.downloadError": "Không thể tải biên bản. Vui lòng thử lại.",
    "transcript.formatLockedAria": "Gói hiện tại không có định dạng này",
    "transcript.formatLockedHint": "Định dạng có biểu tượng khoá không có trong gói hiện tại. Bạn vẫn tải được nếu gói tại thời điểm phiên kết thúc cho phép.",
    "transcript.deleteButton": "Xoá biên bản",
    "transcript.deleteTitle": "Xoá vĩnh viễn biên bản?",
    "transcript.deleteDesc": "Mọi file biên bản và tóm tắt AI của phòng {room} sẽ bị xoá vĩnh viễn và không thể khôi phục.",
    "transcript.deleteConfirm": "Xoá vĩnh viễn",
    "transcript.deleteCancel": "Huỷ",
    "transcript.deleteError": "Không thể xoá biên bản. Vui lòng thử lại.",
    "transcript.deleteSuccess": "Đã xoá biên bản.",
    "history.tab.transcript": "Nội dung bản dịch",
    "history.tab.summary": "Tóm tắt AI",
    "history.tab.analytics": "Phân tích & Chi phí",
    "summary.title": "Tóm tắt cuộc họp bằng AI",
    "summary.generateButton": "✨ Tóm tắt AI ({price} Cr)",
    "summary.generating": "Đang tạo bản tóm tắt AI…",
    "summary.upgradeHint": "Gói hiện tại chưa hỗ trợ Tóm tắt AI. Nâng cấp lên PRO trở lên để sử dụng.",
    "summary.upgradeLink": "Nâng cấp gói",
    "summary.waitingTranscript": "Cần hoàn tất biên bản trước khi tạo bản tóm tắt AI.",
    "summary.failedHint": "Lần tạo trước không thành công; bạn chưa bị trừ Credit.",
    "summary.deletedHint": "Biên bản và bản tóm tắt AI của phòng này đã bị xoá.",
    "summary.loadError": "Không thể tải bản tóm tắt AI.",
    "summary.generateError": "Không thể tạo bản tóm tắt AI.",
    "summary.langLabel": "Ngôn ngữ tóm tắt",
    "summary.downloadMd": "Tải .md",
    "summary.overviewTitle": "Tổng quan",
    "summary.takeawaysTitle": "Ý chính",
    "summary.actionItemsTitle": "Việc cần làm",
    "summary.jumpAria": "Nhảy tới mốc {time} trong biên bản",
    "share.openButton": "Chia sẻ",
    "share.dialogTitle": "Chia sẻ biên bản sau phiên",
    "share.dialogDesc": "Tạo đường dẫn chỉ xem cho người khác đọc lại biên bản mà không cần tài khoản.",
    "share.closeAria": "Đóng hộp thoại chia sẻ",
    "share.expiryLabel": "Thời hạn hiệu lực",
    "share.expiry1d": "1 ngày",
    "share.expiry7d": "7 ngày",
    "share.expiry30d": "30 ngày",
    "share.expiryTranscript": "Đến khi biên bản hết hạn",
    "share.includeSummary": "Kèm bản tóm tắt AI (nếu có)",
    "share.allowDownload": "Cho phép tải xuống file biên bản",
    "share.allowDownloadLocked": "Nâng cấp lên gói BUSINESS trở lên để cho phép người xem tải file.",
    "share.createButton": "Tạo link chia sẻ",
    "share.creating": "Đang tạo link...",
    "share.createError": "Không thể tạo link chia sẻ.",
    "share.createdUrlLabel": "Link chia sẻ (chỉ hiển thị một lần — hãy sao chép ngay)",
    "share.copyUrl": "Sao chép",
    "share.copiedUrl": "Đã chép",
    "share.listTitle": "Danh sách link đã tạo",
    "share.listLoading": "Đang tải danh sách link...",
    "share.listEmpty": "Chưa có link chia sẻ nào.",
    "share.listError": "Không thể tải danh sách link chia sẻ.",
    "share.tokenHintPrefix": "Kết thúc bằng",
    "share.accessCount": "{count} lượt mở",
    "share.lastAccessed": "Mở gần nhất: {time}",
    "share.neverAccessed": "Chưa có lượt mở",
    "share.expiresAt": "Hết hạn: {time}",
    "share.statusActive": "Đang hoạt động",
    "share.statusRevoked": "Đã thu hồi",
    "share.statusExpired": "Đã hết hạn",
    "share.revokeButton": "Thu hồi",
    "share.revokeError": "Không thể thu hồi link chia sẻ.",
    "share.pageLoading": "Đang tải biên bản chia sẻ...",
    "share.pageNotFoundTitle": "Link không tồn tại hoặc đã hết hạn",
    "share.pageNotFoundDesc": "Đường dẫn này có thể đã bị thu hồi, hết hạn hoặc biên bản gốc đã bị xoá.",
    "share.pageRateLimitedTitle": "Quá nhiều yêu cầu",
    "share.pageRetryButton": "Thử lại",
    "share.pageLoadError": "Không thể tải biên bản chia sẻ.",
    "share.pageBadge": "Biên bản chia sẻ (chỉ xem)",
    "share.pageExpires": "Link hết hạn",
    "share.pagePrivacyBanner": "Biên bản này được tạo từ hệ thống phiên dịch & lưu trữ AI. Chỉ phục vụ xem lại theo quyền chia sẻ của Host.",
    "share.pagePendingNotice": "Đang hoàn tất biên bản. Một số tệp tải xuống sẽ sẵn sàng sau ít phút.",
    "analytics.loading": "Đang tải phân tích phiên...",
    "analytics.loadError": "Không thể tải dữ liệu phân tích phiên.",
    "analytics.retry": "Thử lại",
    "analytics.kpiPeak": "Đỉnh người nghe",
    "analytics.kpiAvg": "Trung bình người nghe",
    "analytics.kpiDuration": "Tổng thời lượng",
    "analytics.kpiCredits": "Tổng Credit đã dùng",
    "analytics.exportCsv": "Xuất CSV",
    "analytics.exportPdf": "Xuất PDF",
    "analytics.exportError": "Không thể tải báo cáo phân tích.",
    "analytics.exportLockedHint": "Nâng cấp gói để mở khóa xuất báo cáo",
    "analytics.upgradeTitle": "Mở khóa phân tích người nghe chi tiết",
    "analytics.upgradeDesc": "Nâng cấp lên gói BUSINESS trở lên để xem biểu đồ số người nghe theo thời gian, phân bố ngôn ngữ và xuất báo cáo CSV/PDF.",
    "analytics.upgradeButton": "Xem gói dịch vụ",
    "analytics.timelineTitle": "Số người nghe theo thời gian",
    "analytics.timelineEmpty": "Chưa có dữ liệu chuỗi thời gian cho phiên này.",
    "analytics.timelineAria": "Biểu đồ số người nghe theo thời gian",
    "analytics.languagesTitle": "Phân bố ngôn ngữ người nghe",
    "analytics.languagesEmpty": "Chưa có dữ liệu phân bố ngôn ngữ cho phiên này.",
    "analytics.listenerMinutes": "{minutes} người-phút",
    "analytics.creditsTitle": "Bóc tách Credit tiêu thụ",
    "analytics.creditSessionTime": "Phí thời lượng phòng LIVE",
    "analytics.creditSessionTimeNote": "Tính theo giây thực tế (đã gộp STT, dịch MT, TTS & người nghe).",
    "analytics.creditStt": "Nhận dạng giọng nói (STT)",
    "analytics.creditMt": "Dịch thuật (MT)",
    "analytics.creditTts": "Giọng đọc (TTS)",
    "analytics.creditListeners": "Người nghe",
    "analytics.bucketsTitle": "Phân bổ trừ theo 3 ngăn ví",
    "analytics.bucketPromo": "Promo",
    "analytics.bucketPlan": "Plan",
    "analytics.bucketTopup": "Top-up",
    "analytics.intervalsTitle": "Chi tiết theo từng khoảng ghi nhận",
    "analytics.intervalsEmpty": "Chưa có bản ghi tiêu thụ Credit cho phiên này.",
    "analytics.colDuration": "Thời lượng (s)",
    "analytics.colListenerSec": "Người-giây",
    "analytics.colChars": "MT / TTS (ký tự)",
    "analytics.colDeducted": "Credit trừ",
  },
  en: {
    "feed.emptyIdle": "Room is in the lobby. Subtitles will appear once the Host starts.",
    "feed.emptyActive": "Listening for speech...",
    "feed.emptyPaused": "Session is paused.",
    "feed.emptyEnded": "Session has ended.",
    "feed.sourceTitle": "Source Language",
    "feed.receiving": "● Receiving",
    "feed.sourceAria": "Source language subtitles",
    "feed.segmentFinal": "Final",
    "feed.segmentPartial": "Speaking...",
    "feed.segmentBackfill": "added later",
    "feed.targetTitle": "Translation (Target)",
    "feed.targetLangsAria": "Target languages",
    "feed.viewTargetOnly": "Target only",
    "feed.viewBilingual": "Bilingual",
    "feed.targetAria": "Translated subtitles",
    "feed.translating": "Translating...",

    "qr.loadError": "Unable to load QR code right now. You can still share the link below.",
    "qr.downloadError": "Unable to download QR PNG right now. Please try again.",
    "qr.title": "Share translation room",
    "qr.closeAria": "Close share room dialog",
    "qr.imgAlt": "Join QR code for room {roomCode}",
    "qr.unavailable": "QR code unavailable",
    "qr.joinCodeHeading": "Room join code",
    "qr.passcodeHint": "This room is passcode-protected — remember to share the passcode.",
    "qr.joinUrlLabel": "Quick join link",
    "qr.copied": "Copied",
    "qr.copy": "Copy",
    "qr.downloadPng": "Download QR PNG",
    "qr.done": "Done",

    "config.targetLangsLabel": "Target languages ({sourceLang}):",
    "config.saveLanguages": "Save target languages",
    "config.downloadLabel": "Transcript download (Business+):",
    "config.downloadEnabled": "Download enabled",
    "config.downloadLocked": "Download locked",
    "config.langVi": "Vietnamese",

    "topup.loadError": "Unable to load credit packs.",
    "topup.invalidUrl": "Invalid payment URL. Please try again or contact support.",
    "topup.checkoutError": "Unable to start quick top-up checkout.",
    "topup.title": "Quick Credit Top-up in Session",
    "topup.subtitle": "Checkout opens in a new tab; your live translation & mic stay active.",
    "topup.closeAria": "Close quick top-up dialog",
    "topup.loading": "Loading credit packs...",
    "topup.bonusBadge": "+{bonusPct}% Bonus",
    "topup.receivePrefix": "Receive",
    "topup.topupNow": "Top up now",

    "mic.reconnecting": "Reconnecting audio stream…",
    "mic.lostAudioTitle": "Audio connection lost",
    "mic.lostAudioOfflineHint": "Retrying automatically every 15 seconds.",
    "mic.lostAudioErrorHint": "Audio stream stopped; click to reconnect.",
    "mic.retryNow": "Retry now",
    "mic.reconnect": "Reconnect",
    "mic.reconnectingWithDuration": "Reconnecting... Buffered {seconds}s.",
    "mic.bufferProgress": "Buffered {seconds}s / {maxSeconds}s",
    "mic.bufferNearFull": "Buffer is almost full; oldest audio will be overwritten if offline continues.",
    "mic.lostAudioWarning":
      "Audio from {fromTime} to {toTime} could not be added to the transcript.",
    "mic.pauseRoomButton": "Pause room",
    "mic.pauseRoomError": "Could not pause room. Check your network and try again.",
    "mic.backfillToast": "Syncing {seconds}s of missed audio...",
    "mic.backfillDoneToast": "Finished syncing all missed audio.",
    "mic.backlogDiscardedEnded": "Room has ended, so unsent buffered audio was discarded.",
    "mic.wsConnectionError": "Audio streaming WebSocket connection error.",
    "mic.wsClosed": "Audio connection closed ({code}).",
    "mic.roomNotActiveClosed": "The room is no longer active, so audio streaming stopped.",
    "mic.ingestSuperseded":
      "The room microphone was opened in another connection (another tab or device). This connection has stopped.",
    "mic.protocolError": "Audio streaming protocol error.",
    "mic.noTabSupport": "Your browser does not support sharing tab audio.",
    "mic.noMicSupport": "Your browser does not support microphone capture.",
    "mic.noWebAudioSupport": "Your browser does not support the Web Audio API.",
    "mic.noTabAudioTrack": "The selected tab has no audio track (enable 'Share tab audio').",
    "mic.noWorkletSupport": "Your browser does not support AudioWorklet for 16kHz PCM capture.",
    "mic.labelTab": "Browser tab",
    "mic.labelMic": "Microphone",
    "mic.accessErrorWithReason": "Unable to access {label}: {reason}",
    "mic.accessErrorGeneric": "Unable to access {label}. Please check browser permissions.",
    "mic.captureEnded": "Audio source was disconnected or permission was revoked. Please check and restart capture.",
    "mic.audioContextInterrupted": "Browser suspended audio capture. Please restart audio capture.",
    "mic.sessionExpired": "Your session has expired. Please sign in again.",
    "mic.sourceGroupAria": "Audio input source",
    "mic.sourceMic": "Mic",
    "mic.sourceTab": "Browser Tab",
    "mic.toolbarStopTab": "Stop Tab",
    "mic.toolbarStopMic": "Mute Mic",
    "mic.toolbarCheckTabIdle": "Test Tab Audio (0 Cr)",
    "mic.toolbarStartTab": "Capture Tab",
    "mic.toolbarCheckMicIdle": "Mic Check (0 Cr)",
    "mic.toolbarStartMic": "Start Mic",
    "mic.vadOffShort": "Off",
    "mic.levelTitle": "Audio level",
    "mic.cardTitle": "Microphone Capture & 16kHz PCM WebSocket Stream",
    "mic.cardSubtitleIdle":
      "Local Lobby Mic Check (0 Cr) — test your mic & VAD indicator before clicking START.",
    "mic.cardSubtitleActive":
      "Ready to stream 100ms binary audio frames with a 5s Ring Buffer.",
    "mic.cardSubtitleOther":
      "Audio streaming is paused while the room is not ACTIVE.",
    "mic.cardStopTab": "Stop Tab Share",
    "mic.cardStopMic": "Stop Microphone",
    "mic.cardCheckTabIdle": "Test Tab Audio (0 Cr)",
    "mic.cardStartTab": "Capture Browser Tab",
    "mic.cardCheckMicIdle": "Mic Check (0 Cr)",
    "mic.cardStartMic": "Start Mic & Stream Audio",
    "mic.vadStatusLabel": "VAD Status",
    "mic.vadMicOff": "Mic off",
    "mic.vadSpeaking": "Speaking (VAD=1)",
    "mic.vadSilence": "Silence (VAD=0)",
    "mic.ingestConnectionLabel": "Audio Ingest Connection",
    "mic.ackAndBufferLabel": "ACK Sync & 5s Ring Buffer",

    "guest.invalidRoomCode": "Invalid room code.",
    "guest.checkRoomError": "Translation room not found or has already ended.",
    "guest.roomEndedByHost": "The Host has ended this translation room.",
    "guest.joinError": "Unable to join this room right now.",
    "guest.connectedStatusPrefix": "Connected to room #{roomCode} ·",
    "guest.statusConnecting": "Connecting to room #{roomCode}...",
    "guest.statusReconnecting": "Reconnecting to room #{roomCode}...",
    "guest.statusOffline": "Disconnected from room #{roomCode} · Retrying every 15s",
    "guest.speakerReconnecting":
      "The speaker is not connected right now. Subtitles will resume once they reconnect.",
    "guest.roomPaused": "The room is paused. Subtitles will resume when the Host continues.",
    "guest.roomPausedSpeakerOffline":
      "The room was paused automatically because the speaker was offline for over 15 minutes.",
    "guest.statusError": "Subtitle connection stopped · Room #{roomCode}",
    "guest.retryNow": "Retry now",
    "guest.reconnect": "Reconnect",
    "guest.wsTempError": "Temporary live subtitle connection issue.",
    "guest.wsErrorFallback": "Live subtitle connection error.",
    "guest.wsSessionExpired": "Listener session expired. Please rejoin the room.",
    "guest.wsForbidden": "Listener session expired or unauthorized.",
    "guest.wsRoomNotFound": "Translation room not found.",
    "guest.wsRoomEnded": "The translation room has ended.",
    "guest.wsTooManyConnections": "Too many open listener tabs. Please close another tab and try again.",
    "guest.wsClosedGeneric": "Live subtitle connection closed ({code}).",
    "guest.channelLabel": "Channel",
    "guest.listeningLabel": "Listening:",
    "guest.listenersUnit": "listeners",
    "guest.ttsTitleSupported": "Toggle AI voice (Neural TTS)",
    "guest.ttsTitleUnsupported": "Current plan or language supports text subtitles only",
    "guest.ttsOn": "Audio On",
    "guest.ttsOff": "Audio Off",
    "guest.consentBanner":
      "This session is being translated in real time and may be automatically transcribed by AI under our privacy policy.",
    "guest.listenerViewEyebrow": "VoiceBridge AI · Listener View",
    "guest.joinRoomTitleFallback": "Join room #{roomCode}",
    "guest.checkingRoom": "Checking room code...",
    "guest.roomCodeLabel": "Room code:",
    "guest.displayNameLabel": "Your display name",
    "guest.displayNamePlaceholder": "e.g. Alex Nguyen",
    "guest.passcodeLabel": "Room passcode",
    "guest.passcodePlaceholder": "Enter the passcode from the Host",
    "guest.preferredLangLabel": "Preferred language",
    "guest.langOptionTts": "· AI Voice (TTS)",
    "guest.langOptionSubtitleOnly": "· Subtitles only",
    "guest.roomFullBtn": "Room is at full capacity",
    "guest.joinNowBtn": "Join room now",

    "studio.actionStart": "Start Session (START)",
    "studio.actionPause": "Pause (PAUSE)",
    "studio.actionResume": "Resume (RESUME)",
    "studio.loadError": "Unable to load room details.",
    "studio.stateTransitionSuccess": "Room status changed to {status}.",
    "studio.stateTransitionError": "Unable to change room status.",
    "studio.saveLangsSuccess": "Room target languages saved.",
    "studio.saveLangsError": "Unable to update target languages.",
    "studio.downloadEnabledSuccess": "Enabled transcript download for listeners.",
    "studio.downloadDisabledSuccess": "Disabled transcript download for listeners.",
    "studio.downloadPermissionError": "Unable to update transcript download permission.",
    "studio.loadingRoom": "Loading translation room...",
    "studio.roomNotFound": "Translation room not found.",
    "studio.backToDashboard": "Back to Dashboard",
    "studio.configLockedBadge": "Locked after start",
    "studio.listenersUnit": "listeners",
    "studio.modeDuplex": "1-on-1 Duplex",
    "studio.modeBroadcast": "Broadcast",
    "studio.perMinuteSuffix": "/min",
    "studio.usedCreditsPrefix": "Used:",
    "studio.sidebarSession": "Session",
    "studio.sidebarAudio": "Audio",
    "studio.sidebarTelemetry": "Telemetry",
    "studio.sidebarConfig": "Settings",
    "studio.sidebarShare": "Share",
    "studio.sidebarShareQr": "QR code",
    "studio.listenersLabel": "Listeners",
    "studio.burnRateLabel": "Burn rate",
    "studio.walletLabel": "Credit wallet",
    "studio.endRoomButton": "End room",
    "studio.lowBalanceWarning":
      "Warning: Credit balance is below 5 minutes (~{minutes} min). Top up to avoid interruption.",
    "studio.quickTopupButton": "Quick Top-up",
    "studio.degradationFallback":
      "Credit balance is below 1 minute. TTS audio paused; text subtitles remain active.",
    "studio.goToBillingButton": "Go to Wallet & Billing",
    "transcript.openHistory": "View transcript and downloads",
    "transcript.historyTitle": "Session history",
    "transcript.backToRoom": "Back to room",
    "transcript.metaEnded": "Ended",
    "transcript.metaDuration": "Duration",
    "transcript.metaCredits": "Credits used",
    "transcript.statusLabel": "Transcript",
    "transcript.status.NONE": "Not available",
    "transcript.status.PENDING": "Processing",
    "transcript.status.READY": "Ready",
    "transcript.status.FAILED": "Export failed",
    "transcript.status.DELETED": "Deleted",
    "transcript.hint.NONE": "A transcript is created once the room ends.",
    "transcript.hint.PENDING": "The transcript is being saved. This usually takes less than a minute.",
    "transcript.hint.FAILED": "The transcript could not be saved. Please contact support.",
    "transcript.hint.DELETED": "The transcript was deleted or its plan retention period has ended.",
    "transcript.refreshButton": "Check again",
    "transcript.fullTitle": "Full transcript",
    "transcript.langLabel": "Language",
    "transcript.searchPlaceholder": "Search the transcript...",
    "transcript.searchAria": "Search the transcript",
    "transcript.loading": "Loading transcript...",
    "transcript.loadError": "Unable to load the transcript.",
    "transcript.empty": "The transcript has no sentences yet.",
    "transcript.noMatch": "No sentences match your search.",
    "transcript.downloadTitle": "Download transcript",
    "transcript.subtitleLangLabel": "Subtitle language (SRT/VTT)",
    "transcript.downloadAria": "Download the transcript as {format}",
    "transcript.downloadError": "Unable to download the transcript. Please try again.",
    "transcript.formatLockedAria": "Your current plan does not include this format",
    "transcript.formatLockedHint": "Formats with a lock are not in your current plan. You can still download them if your plan allowed them when the session ended.",
    "transcript.deleteButton": "Delete transcript",
    "transcript.deleteTitle": "Delete the transcript permanently?",
    "transcript.deleteDesc": "All transcript files and the AI summary of room {room} will be deleted permanently and cannot be recovered.",
    "transcript.deleteConfirm": "Delete permanently",
    "transcript.deleteCancel": "Cancel",
    "transcript.deleteError": "Unable to delete the transcript. Please try again.",
    "transcript.deleteSuccess": "The transcript was deleted.",
    "history.tab.transcript": "Full transcript",
    "history.tab.summary": "AI summary",
    "history.tab.analytics": "Analytics & Cost",
    "summary.title": "AI meeting summary",
    "summary.generateButton": "✨ AI summary ({price} Cr)",
    "summary.generating": "Generating AI summary…",
    "summary.upgradeHint": "Your current plan does not include AI Summary. Upgrade to PRO or higher.",
    "summary.upgradeLink": "Upgrade plan",
    "summary.waitingTranscript": "The transcript must finish exporting before generating an AI summary.",
    "summary.failedHint": "The previous attempt failed; you were not charged.",
    "summary.deletedHint": "The transcript and AI summary for this room were deleted.",
    "summary.loadError": "Unable to load AI summary.",
    "summary.generateError": "Unable to generate AI summary.",
    "summary.langLabel": "Summary language",
    "summary.downloadMd": "Download .md",
    "summary.overviewTitle": "Overview",
    "summary.takeawaysTitle": "Key takeaways",
    "summary.actionItemsTitle": "Action items",
    "summary.jumpAria": "Jump to {time} in the transcript",
    "share.openButton": "Share",
    "share.dialogTitle": "Share session transcript",
    "share.dialogDesc": "Create a view-only link so others can read the transcript without signing in.",
    "share.closeAria": "Close share dialog",
    "share.expiryLabel": "Link expiration",
    "share.expiry1d": "1 day",
    "share.expiry7d": "7 days",
    "share.expiry30d": "30 days",
    "share.expiryTranscript": "Until transcript expires",
    "share.includeSummary": "Include AI summary (if available)",
    "share.allowDownload": "Allow transcript file downloads",
    "share.allowDownloadLocked": "Upgrade to BUSINESS or higher to allow file downloads via share links.",
    "share.createButton": "Create share link",
    "share.creating": "Creating link...",
    "share.createError": "Unable to create share link.",
    "share.createdUrlLabel": "Share link (shown once — copy it now)",
    "share.copyUrl": "Copy",
    "share.copiedUrl": "Copied",
    "share.listTitle": "Created links",
    "share.listLoading": "Loading share links...",
    "share.listEmpty": "No share links created yet.",
    "share.listError": "Unable to load share links.",
    "share.tokenHintPrefix": "Ends with",
    "share.accessCount": "{count} opens",
    "share.lastAccessed": "Last opened: {time}",
    "share.neverAccessed": "Not opened yet",
    "share.expiresAt": "Expires: {time}",
    "share.statusActive": "Active",
    "share.statusRevoked": "Revoked",
    "share.statusExpired": "Expired",
    "share.revokeButton": "Revoke",
    "share.revokeError": "Unable to revoke share link.",
    "share.pageLoading": "Loading shared transcript...",
    "share.pageNotFoundTitle": "Link does not exist or has expired",
    "share.pageNotFoundDesc": "This link may have been revoked, expired, or the original transcript was deleted.",
    "share.pageRateLimitedTitle": "Too many requests",
    "share.pageRetryButton": "Retry",
    "share.pageLoadError": "Unable to load shared transcript.",
    "share.pageBadge": "Shared transcript (view-only)",
    "share.pageExpires": "Link expires",
    "share.pagePrivacyBanner": "This transcript was generated by AI translation and recording. Read-only access granted by the Host.",
    "share.pagePendingNotice": "Finalizing transcript export. Download files will be ready shortly.",
    "analytics.loading": "Loading session analytics...",
    "analytics.loadError": "Unable to load session analytics.",
    "analytics.retry": "Retry",
    "analytics.kpiPeak": "Peak listeners",
    "analytics.kpiAvg": "Avg listeners",
    "analytics.kpiDuration": "Total duration",
    "analytics.kpiCredits": "Total credits used",
    "analytics.exportCsv": "Export CSV",
    "analytics.exportPdf": "Export PDF",
    "analytics.exportError": "Unable to download analytics report.",
    "analytics.exportLockedHint": "Upgrade plan to unlock report exports",
    "analytics.upgradeTitle": "Unlock detailed listener analytics",
    "analytics.upgradeDesc": "Upgrade to BUSINESS or higher to view listeners over time, language distribution charts, and export CSV/PDF reports.",
    "analytics.upgradeButton": "View plans",
    "analytics.timelineTitle": "Listeners over time",
    "analytics.timelineEmpty": "No timeline data recorded for this session.",
    "analytics.timelineAria": "Listeners over time chart",
    "analytics.languagesTitle": "Listener language distribution",
    "analytics.languagesEmpty": "No language distribution data recorded for this session.",
    "analytics.listenerMinutes": "{minutes} listener-min",
    "analytics.creditsTitle": "Credit usage breakdown",
    "analytics.creditSessionTime": "LIVE room session fee",
    "analytics.creditSessionTimeNote": "Billed per LIVE second (includes STT, MT, TTS & listeners).",
    "analytics.creditStt": "Speech-to-Text (STT)",
    "analytics.creditMt": "Translation (MT)",
    "analytics.creditTts": "Text-to-Speech (TTS)",
    "analytics.creditListeners": "Listeners",
    "analytics.bucketsTitle": "Deduction by wallet bucket",
    "analytics.bucketPromo": "Promo",
    "analytics.bucketPlan": "Plan",
    "analytics.bucketTopup": "Top-up",
    "analytics.intervalsTitle": "Per-interval usage log",
    "analytics.intervalsEmpty": "No usage intervals recorded for this session.",
    "analytics.colDuration": "Duration (s)",
    "analytics.colListenerSec": "Listener-sec",
    "analytics.colChars": "MT / TTS (chars)",
    "analytics.colDeducted": "Credits",
  },
};
