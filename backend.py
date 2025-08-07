import os
import redis
import ssl  # Import the ssl module
from flask import Flask, request, jsonify, render_template
from werkzeug.utils import secure_filename

import audio_fingerprinting

# --- Configuration ---
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'wav', 'mp3', 'm4a', 'flac'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# --- Redis Connection (Manual Configuration) ---
REDIS_HOST = os.getenv("REDIS_HOST", "redis-17806.c93.us-east-1-3.ec2.redns.redis-cloud.com")
REDIS_PORT = int(os.getenv("REDIS_PORT", 17806))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", "F8RvDjSi8bk0bDTUO7cJp5AJjGRQaQsB")

def get_redis_connection():
    """
    Establishes a connection to Redis, forcing TLSv1.2 for compatibility.
    """
    try:
        # With the correct redis library installed, this will now work.
        ssl_context = ssl.create_default_context()
        ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
        
        r = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            password=REDIS_PASSWORD,
            ssl=True,
            ssl_context=ssl_context,  # This argument is supported in the new library
            decode_responses=True
        )
        r.ping()
        print("✅ Successfully connected to Redis!")
        return r
    except redis.exceptions.ConnectionError as e:
        print(f"❌ Could not connect to Redis: {e}")
        return None
    except Exception as e:
        print(f"❌ An unexpected error occurred during Redis connection: {e}")
        return None

redis_client = get_redis_connection()

if redis_client is None:
    print("FATAL: Could not establish a connection to Redis. The application will not work correctly.")

# --- The rest of your file remains the same ---

def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    if redis_client is None:
        return "Error: Could not connect to the database. Please check the backend logs.", 503
    return render_template('index.html')

@app.route('/add_song', methods=['POST'])
def add_song():
    if redis_client is None:
        return jsonify({"error": "Database connection is not available."}), 503
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    if file and allowed_file(file.filename):
        song_name = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], song_name)
        file.save(filepath)
        try:
            fingerprints = audio_fingerprinting.generate_fingerprints(filepath)
            if not fingerprints:
                 return jsonify({"error": f"Could not generate fingerprints for '{song_name}'."}), 500
            with redis_client.pipeline() as pipe:
                for f_hash, time_offset in fingerprints:
                    pipe.hset("fingerprints", f_hash, f"{song_name}:{time_offset}")
                pipe.execute()
            redis_client.hset("song_info", song_name, "Artist Name (Placeholder)")
        except Exception as e:
            return jsonify({"error": f"Could not process file: {e}"}), 500
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)
        return jsonify({"message": f"'{song_name}' was successfully added to the library."})
    return jsonify({"error": "File type not allowed"}), 400

@app.route('/identify_song', methods=['POST'])
def identify_song():
    if redis_client is None:
        return jsonify({"error": "Database connection is not available."}), 503
    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400
    if file and allowed_file(file.filename):
        filename = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(filepath)
        matches = {}
        try:
            fingerprints = audio_fingerprinting.generate_fingerprints(filepath)
            for f_hash, sample_time in fingerprints:
                result = redis_client.hget("fingerprints", f_hash)
                if result:
                    song_name, db_time = result.split(":")
                    matches[song_name] = matches.get(song_name, 0) + 1
        except Exception as e:
            return jsonify({"error": f"Could not process file: {e}"}), 500
        finally:
            if os.path.exists(filepath):
                os.remove(filepath)
        if not matches:
            return jsonify({"result": "No match found."})
        best_match = max(matches, key=matches.get)
        artist = redis_client.hget("song_info", best_match) or "Unknown Artist"
        return jsonify({
            "result": "Match found!",
            "song": best_match,
            "artist": artist,
            "score": matches[best_match]
        })
    return jsonify({"error": "File type not allowed"}), 400

if __name__ == '__main__':
    app.run(debug=True, port=5001)