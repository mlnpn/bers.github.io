import cv2
import numpy as np
import pygame
import pygame.mixer
import time
import os
from datetime import datetime, time as dtime
import tkinter as tk
from PIL import Image, ImageTk

class BlackboardApp:
    def __init__(self, window):
        self.window = window
        self.window.title("黒板消し忘れ防止システム")
        self.window.geometry("700x640")

        # --- 音楽ファイルの準備 ---
        self.script_dir = os.path.dirname(os.path.abspath(__file__))
        self.music_path = os.path.join(self.script_dir, "alert.mp3")

        pygame.mixer.init()
        if os.path.exists(self.music_path):
            pygame.mixer.music.load(self.music_path)
        self.is_playing = False

        # --- 内部パラメータ ---
        self.bg_gray = None
        self.current_roi_gray = None
        self.CHALK_THRESHOLD = 3.0
        self.ALERT_DELAY = 5.0
        self.start_time = None
        
        self.notify_timer = 0           # Sキー保存通知用タイマー
        self.is_waiting_quit = False    # Qキー終了確認フラグ
        self.quit_prompt_time = 0       # Qキーを押した時刻

        # 休み時間スケジュール設定
        self.RECESS_SCHEDULE = [
            (dtime(9, 25), dtime(9, 50)),
            (dtime(10, 00), dtime(10, 40)),
            (dtime(11, 40), dtime(11, 50)),
            (dtime(13, 20), dtime(13, 40)),
            (dtime(14, 30), dtime(14, 40)),
            (dtime(15, 30), dtime(15, 40)),
        ]

        # --- カメラ初期化 ---
        self.cap = cv2.VideoCapture(0)

        # --- GUI画面の作成 ---
        self.create_widgets()

        # 【常時キー監視】
        # 's' / 'S' で基準保存
        self.window.bind_all('<Key-s>', lambda e: self.capture_background())
        self.window.bind_all('<Key-S>', lambda e: self.capture_background())
        # 'q' / 'Q' で2段階終了
        self.window.bind_all('<Key-q>', lambda e: self.handle_q_key())
        self.window.bind_all('<Key-Q>', lambda e: self.handle_q_key())

        # 映像の更新ループを開始
        self.update_frame()

        self.window.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_widgets(self):
        # カメラ映像表示キャンバス
        self.canvas = tk.Canvas(self.window, width=640, height=480, bg="black")
        self.canvas.pack(pady=10)

        # 保存ボタン
        self.btn_capture = tk.Button(
            self.window, 
            text="📸 綺麗な黒板を基準として保存 ( 'S' キーで即保存 / 'Q' キーで終了 )", 
            font=("Meiryo", 10, "bold"),
            bg="#4CAF50", fg="white",
            command=self.capture_background
        )
        self.btn_capture.pack(pady=5)

        # ステータス表示ラベル
        self.status_label = tk.Label(
            self.window, 
            text="ステータス: 基準画像未登録", 
            font=("Meiryo", 10)
        )
        self.status_label.pack(pady=5)

    def capture_background(self):
        """'s'キーまたはボタン押下でポップアップなしで即時保存"""
        if self.current_roi_gray is not None:
            self.bg_gray = self.current_roi_gray.copy()
            self.notify_timer = time.time()
            print(">> [Sキー検知] 基準画像を即時保存しました！")

    def handle_q_key(self):
        """'q'キーが押された時の二段階終了処理"""
        now = time.time()
        # すでに1回目の'q'が押されていて3秒以内の場合 -> 終了処理
        if self.is_waiting_quit and (now - self.quit_prompt_time <= 3.0):
            print(">> [Qキー再検知] アプリを終了します。")
            self.on_closing()
        else:
            # 1回目の'q'押下 -> 終了確認モードに入る
            self.is_waiting_quit = True
            self.quit_prompt_time = now
            print(">> [Qキー検知] もう一度 'q' を押すと終了します。")

    def is_recess_now(self):
        now = datetime.now().time()
        for start, end in self.RECESS_SCHEDULE:
            if start <= now <= end:
                return True
        return False

    def update_frame(self):
        ret, frame = self.cap.read()
        if ret:
            height, width = frame.shape[:2]
            roi = frame[int(height*0.2):int(height*0.8), int(width*0.2):int(width*0.8)]
            gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
            blur = cv2.GaussianBlur(gray, (5, 5), 0)
            
            self.current_roi_gray = blur

            status_text = ""
            box_color = (0, 255, 0)
            now = time.time()

            # 1. Qキー二段階終了の表示判定（3秒間表示）
            if self.is_waiting_quit and (now - self.quit_prompt_time <= 3.0):
                status_text = "⚠️ アプリを終了しますか？ もう一度 'q' キーを押すと終了します！"
                box_color = (0, 0, 255) # 赤色枠
            elif self.is_waiting_quit and (now - self.quit_prompt_time > 3.0):
                # 3秒経過したらキャンセル
                self.is_waiting_quit = False

            # 2. Sキー保存通知表示（2秒間表示）
            if not self.is_waiting_quit and (now - self.notify_timer < 2.0):
                status_text = "✅ 基準画像を更新・保存しました！"
                box_color = (255, 255, 0) # 黄色枠

            # 3. 通常の監視／スタンバイ判定
            if not self.is_waiting_quit and (now - self.notify_timer >= 2.0):
                if self.is_recess_now():
                    if self.bg_gray is not None:
                        diff = cv2.absdiff(self.bg_gray, blur)
                        _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
                        changed_pixels = cv2.countNonZero(thresh)
                        total_pixels = thresh.shape[0] * thresh.shape[1]
                        chalk_ratio = (changed_pixels / total_pixels) * 100

                        status_text = f"【休み時間中】監視中 (変化率: {chalk_ratio:.1f}%)"

                        if chalk_ratio > self.CHALK_THRESHOLD:
                            if self.start_time is None:
                                self.start_time = time.time()
                            elapsed = time.time() - self.start_time
                            if elapsed > self.ALERT_DELAY and not self.is_playing:
                                if os.path.exists(self.music_path):
                                    pygame.mixer.music.play(-1)
                                    self.is_playing = True
                        else:
                            self.start_time = None
                            if self.is_playing:
                                pygame.mixer.music.stop()
                                self.is_playing = False
                    else:
                        status_text = "【休み時間中】'S' キーを押して綺麗な黒板を保存してください"
                        box_color = (0, 0, 255)
                else:
                    self.start_time = None
                    if self.is_playing:
                        pygame.mixer.music.stop()
                        self.is_playing = False
                    status_text = "【授業中・時間外】スタンバイ状態"
                    box_color = (0, 165, 255)

            # 監視領域の枠描画
            cv2.rectangle(frame, (int(width*0.2), int(height*0.2)), (int(width*0.8), int(height*0.8)), box_color, 2)
            
            # Tkinter表示用変換
            cv2image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(cv2image)
            imgtk = ImageTk.PhotoImage(image=img)
            
            self.canvas.create_image(0, 0, anchor=tk.NW, image=imgtk)
            self.canvas.imgtk = imgtk

            self.status_label.config(text=f"状態: {status_text}")

        self.window.after(15, self.update_frame)

    def on_closing(self):
        if self.cap.isOpened():
            self.cap.release()
        pygame.mixer.quit()
        self.window.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = BlackboardApp(root)
    root.mainloop()