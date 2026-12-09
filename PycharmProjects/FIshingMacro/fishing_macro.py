import sounddevice as sd
import numpy as np
import pyautogui
import time
from scipy.io.wavfile import read
from scipy.signal import correlate

samplerate = 44100

# load reference splash sound
ref_rate, ref_audio = read("splash_reference.wav")
ref_audio = ref_audio.flatten()
ref_audio = ref_audio / np.max(np.abs(ref_audio))

PIXELS_PER_CM = 37
MOVE_DISTANCE_CM = 5

def detect_splash(audio):

    audio = audio.flatten()
    audio = audio / (np.max(np.abs(audio)) + 1e-6)

    correlation = correlate(audio, ref_audio, mode="valid")

    score = np.max(np.abs(correlation))

    return score > 50


def fish_action():

    pyautogui.rightClick()

    pyautogui.moveRel(PIXELS_PER_CM * MOVE_DISTANCE_CM, 0)

    time.sleep(0.05)

    pyautogui.rightClick()


print("Listening for splash...")

while True:

    audio = sd.rec(int(0.5 * samplerate), samplerate=samplerate, channels=1)
    sd.wait()

    if detect_splash(audio):

        print("Splash detected!")

        fish_action()

        time.sleep(1)