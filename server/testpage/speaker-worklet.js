// Plays the patient's voice. Each answer waits a moment before it starts, so that small network delays stay inaudible.

const FADE = 120 // samples (5 ms), so that an interruption does not click

class Speaker extends AudioWorkletProcessor {
  constructor({ processorOptions: { delay } }) {
    super()
    this.delay = delay
    this.sum = 0
    this.count = 0
    this.clear()
    this.port.onmessage = ({ data }) => {
      if (data === 'stop') {
        if (this.playing) this.fade = FADE
        else this.clear()
        return
      }
      if (this.fade !== null) this.clear() // the next answer begins before the old one has faded out
      this.queue.push(new Int16Array(data))
      this.waiting += data.byteLength / 2
    }
  }

  clear() {
    this.queue = []
    this.at = 0 // position in the first piece of the queue
    this.waiting = 0 // samples in the queue
    this.waited = 0
    this.playing = false
    this.fade = null
  }

  process(_, [[output]]) {
    if (!this.playing && this.waiting > 0) {
      this.waited += output.length
      this.playing = this.waiting >= this.delay || this.waited >= this.delay
    }
    for (let i = 0; this.playing && i < output.length; i++) {
      const gain = this.fade === null ? 1 : this.fade-- / FADE
      if (gain <= 0) {
        this.clear()
        break
      }
      output[i] = (this.queue[0][this.at++] / 32768) * gain
      this.sum += output[i] * output[i]
      this.waiting--
      if (this.at === this.queue[0].length) {
        this.queue.shift()
        this.at = 0
        if (this.queue.length === 0) this.clear()
      }
    }
    this.count += output.length
    if (this.count >= sampleRate / 20) {
      this.port.postMessage({ loudness: Math.sqrt(this.sum / this.count) * 32767 })
      this.sum = this.count = 0
    }
    return true
  }
}

registerProcessor('speaker', Speaker)
