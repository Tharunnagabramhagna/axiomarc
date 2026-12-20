import { Mic, MicOff, Square, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocale } from '../../i18n/locale'

type SpeechRecInstance = {
  lang: string
  continuous: boolean
  interimResults: boolean
  onresult:
    | ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void)
    | null
  onerror: ((ev: { error?: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  stop: () => void
}

type SpeechRecCtor = new () => SpeechRecInstance

function getSpeechCtor(): SpeechRecCtor | null {
  if (typeof window === 'undefined') return null
  const w = window as unknown as {
    SpeechRecognition?: SpeechRecCtor
    webkitSpeechRecognition?: SpeechRecCtor
  }
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null
}

export function ArcVoicePanel({
  onSubmitTranscript,
}: {
  onSubmitTranscript?: (text: string) => void
}) {
  const { t, lang } = useLocale()
  const [supported] = useState(() => !!getSpeechCtor())
  const [listening, setListening] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [statusMsg, setStatusMsg] = useState('')
  const recRef = useRef<SpeechRecInstance | null>(null)

  useEffect(() => {
    return () => {
      try {
        recRef.current?.stop()
        window.speechSynthesis?.cancel()
      } catch {
        /* ignore cleanup errors */
      }
    }
  }, [])

  function startListening() {
    const Ctor = getSpeechCtor()
    if (!Ctor) {
      setStatusMsg(
        t(
          'Browser speech recognition is unavailable here — use the editable text box below.',
          'इस ब्राउज़र में वॉइस इनपुट उपलब्ध नहीं है — नीचे टेक्स्ट बॉक्स का उपयोग करें।',
        ),
      )
      return
    }
    try {
      const rec = new Ctor()
      rec.lang = lang === 'hi' ? 'hi-IN' : 'en-IN'
      rec.continuous = false
      rec.interimResults = false
      rec.onresult = (ev) => {
        const res = ev.results?.[0]?.[0]?.transcript ?? ''
        setTranscript(res)
        setStatusMsg(
          t(
            'Review and edit the transcript before sending (especially minus signs and exponents).',
            'भेजने से पहले ट्रांस्क्रिप्ट जाँचें और सुधारें।',
          ),
        )
      }
      rec.onerror = (ev) => {
        setListening(false)
        setStatusMsg(
          ev.error === 'not-allowed'
            ? t(
                'Microphone permission was denied. Type your question below instead.',
                'माइक्रोफ़ोन अनुमति नहीं मिली। कृपया नीचे टाइप करें।',
              )
            : t(
                'Could not capture speech clearly. Please retry or type below.',
                'आवाज़ स्पष्ट नहीं मिली। पुनः प्रयास करें या टाइप करें।',
              ),
        )
      }
      rec.onend = () => setListening(false)
      recRef.current = rec
      setListening(true)
      setStatusMsg(t('Listening…', 'सुन रहा है…'))
      rec.start()
    } catch {
      setListening(false)
      setStatusMsg(
        t(
          'Voice capture could not start. Use text input below.',
          'वॉइस शुरू नहीं हो सकी। नीचे टेक्स्ट लिखें।',
        ),
      )
    }
  }

  function stopListening() {
    recRef.current?.stop()
    setListening(false)
  }

  function speakPreview() {
    if (!('speechSynthesis' in window) || !transcript.trim()) return
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(transcript)
    utter.lang = lang === 'hi' ? 'hi-IN' : 'en-IN'
    window.speechSynthesis.speak(utter)
  }

  return (
    <div className="flow" style={{ gap: '12px' }}>
      <p className="text-sm muted">
        {t(
          'Turn-based voice tutoring via your browser speech service (no raw audio is stored by AxiomArc). Transcripts always pass through the standard verified tutor & answer-lock pipeline.',
          'ब्राउज़र स्पीच सेवा द्वारा बारी-आधारित वॉइस ट्यूटर (कोई ऑडियो सहेजा नहीं जाता)।',
        )}
      </p>
      <div className="row wrap-actions" style={{ gap: '8px' }}>
        <button
          type="button"
          className="btn primary composer-mini-btn"
          onClick={listening ? stopListening : startListening}
        >
          {listening ? <MicOff /> : <Mic />}
          {listening
            ? t('Stop listening', 'सुनना बंद करें')
            : t('Start voice input', 'वॉइस इनपुट शुरू करें')}
        </button>
        <button
          type="button"
          className="btn secondary composer-mini-btn"
          disabled={!transcript.trim()}
          onClick={speakPreview}
        >
          <Volume2 />
          {t('Speak back', 'सुनें')}
        </button>
        <button
          type="button"
          className="btn ghost composer-mini-btn"
          onClick={() => window.speechSynthesis?.cancel()}
        >
          <Square />
          {t('Stop audio', 'ऑडियो रोकें')}
        </button>
      </div>
      {!supported && (
        <p className="text-sm muted">
          {t(
            'Text-only fallback active: Web Speech API is not supported in this browser.',
            'टेक्स्ट फ़ॉलबैक सक्रिय: इस ब्राउज़र में Web Speech API समर्थित नहीं है।',
          )}
        </p>
      )}
      {statusMsg && (
        <p className="text-sm" role="status">
          {statusMsg}
        </p>
      )}
      <label className="flow" style={{ gap: '6px' }}>
        {t(
          'Editable transcript (verify math symbols before submitting)',
          'संपादन योग्य ट्रांस्क्रिप्ट',
        )}
        <textarea
          rows={3}
          className="math"
          value={transcript}
          placeholder="e.g. Solve 2x + 3 = 11 or explain the quadratic formula"
          onChange={(e) => setTranscript(e.target.value)}
        />
      </label>
      {onSubmitTranscript && (
        <button
          type="button"
          className="btn primary"
          style={{ justifySelf: 'start', width: 'auto' }}
          disabled={!transcript.trim()}
          onClick={() => onSubmitTranscript(transcript.trim())}
        >
          {t('Send to AI Tutor', 'AI ट्यूटर को भेजें')}
        </button>
      )}
    </div>
  )
}
