import cv2
import mediapipe as mp
import math

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils

cap = cv2.VideoCapture(0)

last_dial_value = 0
controlling_hand_label = None  # “Left” or “Right”
other_hand_present = False

with mp_hands.Hands(
    static_image_mode=False,
    max_num_hands=2,
    min_detection_confidence=0.7,
    min_tracking_confidence=0.6,
) as hands:

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame = cv2.flip(frame, 1)
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = hands.process(frame_rgb)

        dial_value = last_dial_value

        hand_count = 0
        detected_labels = []

        if results.multi_hand_landmarks and results.multi_handedness:
            hand_count = len(results.multi_hand_landmarks)
            for handedness in results.multi_handedness:
                detected_labels.append(handedness.classification[0].label)  # “Left” or “Right” from MediaPipe

            # Determine controlling hand if not yet chosen and only one hand
            if controlling_hand_label is None and hand_count == 1:
                controlling_hand_label = detected_labels[0]

            # If both hands present, mark other_hand_present = True
            other_hand_present = (hand_count >= 2)

            # If only controlling hand present, update dial
            for hand_landmarks, handedness in zip(results.multi_hand_landmarks, results.multi_handedness):
                label = handedness.classification[0].label
                if label == controlling_hand_label and not other_hand_present:
                    # Compute angle from wrist to index tip
                    wrist = hand_landmarks.landmark[0]
                    index_tip = hand_landmarks.landmark[8]
                    dx = index_tip.x - wrist.x
                    dy = index_tip.y - wrist.y
                    angle_rad = math.atan2(dy, dx)
                    angle_deg = math.degrees(angle_rad)
                    if angle_deg < 0:
                        angle_deg += 360

                    # Map “down = 270° → dial 100, side = 0” (upside down logic)
                    diff = abs(angle_deg - 270)
                    diff = min(diff, 360 - diff)
                    raw_dial = 100 * (1 - (diff / 90))
                    raw_dial = max(0, raw_dial)
                    raw_dial = int(round(raw_dial))

                    dial_value = raw_dial
                    last_dial_value = dial_value

                    # Draw controlling hand landmarks
                    cyan = (255, 255, 0)
                    mp_draw.draw_landmarks(
                        frame,
                        hand_landmarks,
                        mp_hands.HAND_CONNECTIONS,
                        mp_draw.DrawingSpec(color=cyan, thickness=2, circle_radius=2),
                        mp_draw.DrawingSpec(color=cyan, thickness=1, circle_radius=1),
                    )
                else:
                    # Draw the “other” hand in a different color
                    grey = (128, 128, 128)
                    mp_draw.draw_landmarks(
                        frame,
                        hand_landmarks,
                        mp_hands.HAND_CONNECTIONS,
                        mp_draw.DrawingSpec(color=grey, thickness=1, circle_radius=1),
                        mp_draw.DrawingSpec(color=grey, thickness=1, circle_radius=1),
                    )
        else:
            # No hands detected: keep zoom / value locked
            other_hand_present = False

        # Zoom calculation (based on last_dial_value)
        min_zoom = 1.0
        max_zoom = 5.0
        zoom_factor = min_zoom + ((last_dial_value / 100.0) * (max_zoom - min_zoom))

        h, w, _ = frame.shape
        new_w = int(w / zoom_factor)
        new_h = int(h / zoom_factor)
        x1 = (w - new_w) // 2
        y1 = (h - new_h) // 2

        cropped = frame[y1 : y1 + new_h, x1 : x1 + new_w]
        zoomed = cv2.resize(cropped, (w, h), interpolation=cv2.INTER_LINEAR)

        cv2.putText(zoomed, f"Dial: {last_dial_value}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 0), 2)
        cv2.putText(zoomed, f"Zoom: {zoom_factor:.2f}x", (10, 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 0), 2)

        # Indicate if control is frozen
        if other_hand_present:
            cv2.putText(zoomed, "CONTROL FROZEN (2 hands)", (10, 90),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)

        cv2.imshow("Dial Zoom with Freeze on 2 Hands", zoomed)

        if cv2.waitKey(1) & 0xFF == 27:
            break

cap.release()
cv2.destroyAllWindows()
