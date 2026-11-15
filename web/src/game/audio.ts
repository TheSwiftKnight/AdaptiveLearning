export function questionAudio(url: string, onChange: () => void) {
  const audio = new Audio(url)
  let firstEndedAt: number | undefined
  let replays = 0
  let playing = false
  let failed = false
  let disposed = false

  audio.addEventListener('ended', () => {
    if (disposed) return
    firstEndedAt ??= performance.now()
    playing = false
    onChange()
  })

  function fail() {
    if (disposed) return
    playing = false
    failed = true
    onChange()
  }
  audio.addEventListener('error', fail)

  return {
    get playing() { return playing },
    get failed() { return failed },
    get ready() { return firstEndedAt !== undefined && !playing && !failed },
    get replays() { return replays },
    responseTime: () => firstEndedAt === undefined ? undefined : (performance.now() - firstEndedAt) / 1000,
    async play() {
      if (playing || disposed) return
      const replaying = firstEndedAt !== undefined
      playing = true
      failed = false
      onChange()
      if (audio.error) audio.load()
      audio.currentTime = 0
      try {
        await audio.play()
        if (replaying && !disposed) replays++
      } catch {
        fail()
      }
    },
    dispose() {
      disposed = true
      audio.pause()
      audio.removeAttribute('src')
      audio.load()
    },
  }
}
