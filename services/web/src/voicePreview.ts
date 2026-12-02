type LocalRecognition = EventTarget & {
  processLocally: boolean;
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start(track: MediaStreamTrack): void;
  abort(): void;
};

type LocalRecognitionApi = {
  new (): LocalRecognition;
  available(options: { langs: string[]; processLocally: boolean }): Promise<string>;
};

export function startVoicePreview(track: MediaStreamTrack, show: (text: string) => void): () => void {
  const api = (window as Window & { SpeechRecognition?: LocalRecognitionApi }).SpeechRecognition;
  let active = true;
  let recognition: LocalRecognition | undefined;
  const lang = 'ru-RU';

  if (typeof api?.available === 'function' && 'processLocally' in api.prototype) {
    void api.available({ langs: [lang], processLocally: true }).then(availability => {
      if (!active || availability !== 'available' || track.readyState !== 'live') return;
      const local = new api();
      local.processLocally = true;
      local.lang = lang;
      local.continuous = true;
      local.interimResults = true;
      local.addEventListener('result', event => {
        if (!active) return;
        const { results } = event as Event & { results: ArrayLike<ArrayLike<{ transcript: string }>> };
        show(Array.from(results, result => result[0]?.transcript.trim()).filter(Boolean).join(' ').slice(0, 4000));
      });
      local.start(track);
      recognition = local;
    }).catch(() => undefined);
  }

  return () => {
    active = false;
    recognition?.abort();
  };
}
