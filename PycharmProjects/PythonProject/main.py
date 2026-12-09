import cv2
import numpy as np
import os

# Load your expression-to-image mapping
expression_images = {
    "happy": "images/happy.jpg",
    "sad": "images/sad.png",
    "angry": "images/angry.jpg",
    "surprise": "images/surprised.jpg",
    "neutral": "images/neutral.gif"
}

class EmotionDetector:
    def __init__(self):
        self.face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')
        self.eye_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_eye.xml')
        
    def detect_skin(self, frame):
        """Detect skin color regions (for hand detection)"""
        # Convert to HSV for better skin detection
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        
        # Define skin color range in HSV
        lower_skin = np.array([0, 20, 70], dtype=np.uint8)
        upper_skin = np.array([20, 255, 255], dtype=np.uint8)
        
        # Create mask for skin
        skin_mask = cv2.inRange(hsv, lower_skin, upper_skin)
        
        # Apply morphological operations to clean up mask
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (11, 11))
        skin_mask = cv2.erode(skin_mask, kernel, iterations=2)
        skin_mask = cv2.dilate(skin_mask, kernel, iterations=2)
        skin_mask = cv2.GaussianBlur(skin_mask, (3, 3), 0)
        
        return skin_mask
    
    def detect_raised_hands(self, frame, face_rect, skin_mask):
        """Detect both hands raised up with palms facing camera - for HAPPY"""
        (fx, fy, fw, fh) = face_rect
        frame_h, frame_w = frame.shape[:2]
        
        # Define regions ABOVE face for raised hands
        hands_y1 = max(0, fy - fh)  # Above the face
        hands_y2 = fy + fh // 4      # Just above/at top of face
        
        # Left hand region (upper left)
        left_hand_x1 = max(0, fx - fw)
        left_hand_x2 = fx + fw // 3
        
        # Right hand region (upper right)
        right_hand_x1 = fx + 2 * fw // 3
        right_hand_x2 = min(frame_w, fx + 2 * fw)
        
        # Extract regions
        left_region = skin_mask[hands_y1:hands_y2, left_hand_x1:left_hand_x2]
        right_region = skin_mask[hands_y1:hands_y2, right_hand_x1:right_hand_x2]
        
        # Calculate skin ratio (palms create large skin areas)
        left_skin_ratio = np.sum(left_region > 0) / (left_region.size + 1) if left_region.size > 0 else 0
        right_skin_ratio = np.sum(right_region > 0) / (right_region.size + 1) if right_region.size > 0 else 0
        
        # Find contours to detect palm shapes
        left_contours, _ = cv2.findContours(left_region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        right_contours, _ = cv2.findContours(right_region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Check for large contours (open palms are large)
        left_has_palm = any(cv2.contourArea(c) > 1500 for c in left_contours)
        right_has_palm = any(cv2.contourArea(c) > 1500 for c in right_contours)
        
        # Draw detection zones
        cv2.rectangle(frame, (left_hand_x1, hands_y1), (left_hand_x2, hands_y2), (0, 255, 0), 2)
        cv2.rectangle(frame, (right_hand_x1, hands_y1), (right_hand_x2, hands_y2), (0, 255, 0), 2)
        
        # Both hands should be raised with good skin visibility
        hands_raised = (left_skin_ratio > 0.20 and right_skin_ratio > 0.20) or (left_has_palm and right_has_palm)
        
        return hands_raised, left_skin_ratio, right_skin_ratio
    
    def detect_low_palms(self, frame, face_rect, skin_mask):
        """Detect open palms positioned LOW (below or at face level) - for SURPRISE"""
        (fx, fy, fw, fh) = face_rect
        frame_h, frame_w = frame.shape[:2]
        
        # Define regions for LOW hands (at face level and below)
        # These regions are lower than the raised hands zones
        low_y1 = fy + fh // 2  # Start from middle of face
        low_y2 = min(frame_h, fy + fh + fh // 2)  # Extend below face
        
        # Left palm region (lower left)
        left_palm_x1 = max(0, fx - fw)
        left_palm_x2 = fx + fw // 4
        
        # Right palm region (lower right)
        right_palm_x1 = fx + 3 * fw // 4
        right_palm_x2 = min(frame_w, fx + 2 * fw)
        
        # Extract regions
        left_region = skin_mask[low_y1:low_y2, left_palm_x1:left_palm_x2]
        right_region = skin_mask[low_y1:low_y2, right_palm_x1:right_palm_x2]
        
        # Calculate skin ratio (open palms create large skin areas)
        left_skin_ratio = np.sum(left_region > 0) / (left_region.size + 1) if left_region.size > 0 else 0
        right_skin_ratio = np.sum(right_region > 0) / (right_region.size + 1) if right_region.size > 0 else 0
        
        # Find contours to detect open palm shapes
        left_contours, _ = cv2.findContours(left_region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        right_contours, _ = cv2.findContours(right_region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        # Check for large contours (open palms have bigger area than fists)
        left_has_palm = any(cv2.contourArea(c) > 1200 for c in left_contours)
        right_has_palm = any(cv2.contourArea(c) > 1200 for c in right_contours)
        
        # Draw detection zones (cyan for surprise)
        cv2.rectangle(frame, (left_palm_x1, low_y1), (left_palm_x2, low_y2), (255, 255, 0), 2)
        cv2.rectangle(frame, (right_palm_x1, low_y1), (right_palm_x2, low_y2), (255, 255, 0), 2)
        
        # Both palms should be visible and low
        low_palms = (left_skin_ratio > 0.18 and right_skin_ratio > 0.18) or (left_has_palm and right_has_palm)
        
        return low_palms, left_skin_ratio, right_skin_ratio
    
    def detect_fists_near_face(self, frame, face_rect, skin_mask):
        """Detect if there are fist-like shapes (hands) near face - for SAD"""
        (fx, fy, fw, fh) = face_rect
        
        # Define regions to the left and right of face
        frame_h, frame_w = frame.shape[:2]
        
        # Left side of face (closer to face for SAD)
        left_x1 = max(0, fx - fw // 2)
        left_x2 = fx + fw // 4
        left_y1 = fy + fh // 4
        left_y2 = fy + 3 * fh // 4
        
        # Right side of face
        right_x1 = fx + 3 * fw // 4
        right_x2 = min(frame_w, fx + 2*fw)
        right_y1 = fy
        right_y2 = fy + fh
        
        # Also check slightly lower regions (fists can be lower)
        lower_left_y1 = fy + fh // 3
        lower_left_y2 = fy + fh + fh // 3
        
        lower_right_y1 = fy + fh // 3
        lower_right_y2 = fy + fh + fh // 3
        
        # Check for skin in all regions
        left_region = skin_mask[left_y1:left_y2, left_x1:left_x2]
        right_region = skin_mask[right_y1:right_y2, right_x1:right_x2]
        lower_left = skin_mask[lower_left_y1:lower_left_y2, left_x1:left_x2]
        lower_right = skin_mask[lower_right_y1:lower_right_y2, right_x1:right_x2]
        
        # Calculate skin presence
        left_skin = np.sum(left_region > 0) / (left_region.size + 1)
        right_skin = np.sum(right_region > 0) / (right_region.size + 1)
        lower_left_skin = np.sum(lower_left > 0) / (lower_left.size + 1)
        lower_right_skin = np.sum(lower_right > 0) / (lower_right.size + 1)
        
        # Fists detected if skin present on both sides (upper or lower)
        left_fist = left_skin > 0.12 or lower_left_skin > 0.12
        right_fist = right_skin > 0.12 or lower_right_skin > 0.12
        
        fists_visible = left_fist and right_fist
        
        # Draw detection zones (cyan for surprise)
        cv2.rectangle(frame, (left_x1, left_y1), (left_x2, left_y2), (255, 255, 0), 1)
        cv2.rectangle(frame, (right_x1, right_y1), (right_x2, right_y2), (255, 255, 0), 1)
        cv2.rectangle(frame, (left_x1, lower_left_y1), (left_x2, lower_left_y2), (255, 255, 0), 1)
        cv2.rectangle(frame, (right_x1, lower_right_y1), (right_x2, lower_right_y2), (255, 255, 0), 1)
        
        return fists_visible, left_fist, right_fist
    
    def detect_fists_near_face(self, frame, face_rect, skin_mask):
        """Detect if there are fist-like shapes (hands) near face - for SAD"""
        (fx, fy, fw, fh) = face_rect
        
        # Define regions to the left and right of face
        frame_h, frame_w = frame.shape[:2]
        
        # Left side of face (closer to face for SAD)
        left_x1 = max(0, fx - fw // 2)
        left_x2 = fx + fw // 4
        left_y1 = fy + fh // 4
        left_y2 = fy + 3 * fh // 4
        
        # Right side of face (closer to face for SAD)
        right_x1 = fx + 3 * fw // 4
        right_x2 = min(frame_w, fx + fw + fw // 2)
        right_y1 = fy + fh // 4
        right_y2 = fy + 3 * fh // 4
        
        # Check for skin regions (hands) on both sides
        left_region = skin_mask[left_y1:left_y2, left_x1:left_x2]
        right_region = skin_mask[right_y1:right_y2, right_x1:right_x2]
        
        # Calculate amount of skin in each region
        left_skin_ratio = np.sum(left_region > 0) / (left_region.size + 1)
        right_skin_ratio = np.sum(right_region > 0) / (right_region.size + 1)
        
        # Draw detection regions (purple for sad)
        cv2.rectangle(frame, (left_x1, left_y1), (left_x2, left_y2), (255, 0, 255), 2)
        cv2.rectangle(frame, (right_x1, right_y1), (right_x2, right_y2), (255, 0, 255), 2)
        
        # Both sides should have significant skin presence (fists close to face)
        has_fists = left_skin_ratio > 0.18 and right_skin_ratio > 0.18
        
        return has_fists, left_skin_ratio, right_skin_ratio
    
    def detect_teeth(self, roi_gray):
        """Detect teeth showing for angry expression"""
        h, w = roi_gray.shape
        
        # Focus on mouth region
        mouth_y1 = int(h * 0.68)
        mouth_y2 = int(h * 0.95)
        mouth_x1 = int(w * 0.25)
        mouth_x2 = int(w * 0.75)
        
        mouth_roi = roi_gray[mouth_y1:mouth_y2, mouth_x1:mouth_x2]
        
        if mouth_roi.size == 0:
            return False
        
        # Calculate mouth metrics
        mouth_variance = np.std(mouth_roi)
        
        # Detect bright pixels (teeth are bright)
        bright_threshold = np.percentile(mouth_roi, 75)
        bright_pixels = np.sum(mouth_roi > bright_threshold)
        bright_ratio = bright_pixels / mouth_roi.size
        
        # Edge detection for mouth structure
        edges = cv2.Canny(mouth_roi, 30, 100)
        edge_density = np.sum(edges > 0) / edges.size
        
        # Teeth showing with tension
        teeth_visible = bright_ratio > 0.15 and edge_density > 0.10 and mouth_variance > 35
        
        return teeth_visible
    
    def detect_frown(self, roi_gray):
        """Detect frowning for angry expression"""
        h, w = roi_gray.shape
        
        # Focus on eyebrow/forehead region
        brow_y1 = int(h * 0.15)
        brow_y2 = int(h * 0.35)
        brow_roi = roi_gray[brow_y1:brow_y2, :]
        
        if brow_roi.size == 0:
            return False
        
        # Detect edges in brow region (furrowed brows have more edges)
        edges = cv2.Canny(brow_roi, 50, 150)
        edge_density = np.sum(edges > 0) / edges.size
        
        # Analyze vertical lines (frown lines)
        vertical_edges = cv2.Sobel(brow_roi, cv2.CV_64F, 1, 0, ksize=3)
        vertical_strength = np.mean(np.abs(vertical_edges))
        
        is_frowning = edge_density > 0.12 and vertical_strength > 20
        
        return is_frowning
    
    def detect_emotion(self, frame, gray):
        """Detect emotion based on custom gestures and expressions"""
        faces = self.face_cascade.detectMultiScale(gray, 1.3, 5, minSize=(120, 120))
        
        if len(faces) == 0:
            return None, None, frame
        
        # Get largest face
        (x, y, w, h) = max(faces, key=lambda rect: rect[2] * rect[3])
        
        # Extract face ROI
        roi_gray = gray[y:y+h, x:x+w]
        roi_color = frame[y:y+h, x:x+w]
        
        # Detect skin regions (for hands)
        skin_mask = self.detect_skin(frame)
        
        # Detect various features
        hands_raised, left_raised, right_raised = self.detect_raised_hands(frame, (x, y, w, h), skin_mask)
        has_fists_close, left_fist, right_fist = self.detect_fists_near_face(frame, (x, y, w, h), skin_mask)
        low_palms, left_palm, right_palm = self.detect_low_palms(frame, (x, y, w, h), skin_mask)
        teeth_visible = self.detect_teeth(roi_gray)
        is_frowning = self.detect_frown(roi_gray)
        
        # Decision logic based on your specifications
        emotion = "neutral"
        confidence = 0.5
        
        # HAPPY: Both hands raised with palms facing camera
        if hands_raised:
            emotion = "happy"
            confidence = min(0.95, 0.65 + (left_raised + right_raised))
            cv2.putText(frame, "HANDS RAISED UP!", (10, 90), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        
        # SURPRISE: Open palms positioned LOW
        elif low_palms:
            emotion = "surprise"
            confidence = min(0.95, 0.65 + (left_palm + right_palm))
            cv2.putText(frame, "PALMS LOW!", (10, 90), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
        
        # SAD: 2 fists close to/in front of face
        elif has_fists_close:
            emotion = "sad"
            confidence = min(0.95, 0.60 + (left_fist + right_fist))
            cv2.putText(frame, "FISTS IN FRONT OF FACE", (10, 90), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 255), 2)
        
        # ANGRY: Frowning + teeth showing
        elif is_frowning and teeth_visible:
            emotion = "angry"
            confidence = 0.85
            cv2.putText(frame, "FROWN + TEETH", (10, 90), 
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
        
        # NEUTRAL: Nothing special happening
        else:
            emotion = "neutral"
            confidence = 0.70
        
        # Draw face rectangle
        cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)
        
        return emotion, confidence, frame

# Initialize
detector = EmotionDetector()
cap = cv2.VideoCapture(0)

print("=== Custom Emotion Detection ===")
print("\nGestures:")
print("😊 HAPPY: Raise both hands UP with palms facing camera")
print("😮 SURPRISE: Show open palms positioned LOW (at or below face level)")
print("😢 SAD: Put both fists close to/in front of your face")
print("😡 ANGRY: Frown + show your teeth (grit teeth)")
print("😐 NEUTRAL: Relaxed face, no gestures")
print("\nPress 'q' to quit\n")

current_emotion = "neutral"
emotion_history = []

while True:
    ret, frame = cap.read()
    if not ret:
        break
    
    frame = cv2.flip(frame, 1)  # Mirror
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    
    # Detect emotion
    emotion, confidence, frame = detector.detect_emotion(frame, gray)
    
    if emotion:
        # Add to history for smoothing
        emotion_history.append(emotion)
        if len(emotion_history) > 10:
            emotion_history.pop(0)
        
        # Use most frequent emotion
        if len(emotion_history) >= 5:
            current_emotion = max(set(emotion_history), key=emotion_history.count)
        else:
            current_emotion = emotion
        
        # Display confidence
        cv2.putText(frame, f"{emotion.upper()} ({confidence:.2f})", (10, 60), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 0), 2)
    else:
        cv2.putText(frame, "No face detected!", (10, 60), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
    
    # Display current emotion
    cv2.putText(frame, f"Current: {current_emotion.upper()}", (10, 30), 
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
    
    # Show corresponding image
    if current_emotion in expression_images:
        img_path = expression_images[current_emotion]
        if os.path.exists(img_path):
            try:
                if img_path.endswith('.gif'):
                    gif_cap = cv2.VideoCapture(img_path)
                    ret_gif, img = gif_cap.read()
                    gif_cap.release()
                else:
                    img = cv2.imread(img_path)
                
                if img is not None:
                    img_resized = cv2.resize(img, (300, 300))
                    cv2.imshow('Detected Emotion', img_resized)
            except:
                pass
    
    # Show webcam
    cv2.imshow('Emotion Recognition', frame)
    
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
