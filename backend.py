import os
import redis
from flask import Flask, request, jsonify, render_template
from werkzeug.utils import secure_filename

# Import our custom fingerprinting module
import audio_fingerprinting

# --- Configuration ---
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'wav', 'mp3', 'm4a', 'flac'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app = Flask(__name__)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# --- Redis Connection ---
REDIS_URI = os.getenv(
    "REDIS_URI",
    "rediss://default:F8RvDjSi8bk0bDTUO7cJp5AJjGRQaQsB@redis-17806.c93.us-east-1-3.ec2.redns.redis-cloud.com:17806"
)

def get_redis_connection():
    """Establishes a connection to the Redis database using a URI."""
    try:
        # Use from_url to parse the entire connection string
        # THE FIX IS HERE: We've added ssl_cert_reqs=None to the connection options.
        r = redis.from_url(
            REDIS_URI, 
            decode_responses=True, 
            ssl_cert_reqs=None  # This disables SSL certificate verification
        )
        r.ping()
        print("Successfully connected to Redis.")
        return r
    except redis.exceptions.ConnectionError as e:
        print(f"Could not connect to Redis using the provided URI: {e}")
        return None
    except Exception as e:
        print(f"An unexpected error occurred during Redis connection: {e}")
        return None

redis_client = get_redis_connection()
# Check if connection failed on startup
if redis_client is None:
    print("FATAL: Could not establish a connection to Redis. The application will not work correctly.")


def allowed_file(filename):
    """Checks if the file extension is allowed."""
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# --- Frontend Route ---
@app.route('/')
def index():
    """Renders the main HTML page."""
    # Check if Redis is available before rendering the page
    if redis_client is None:
        return "Error: Could not connect to the database. Please check the backend logs.", 503
    return render_template('index.html')

# --- API Routes ---
# ... (the rest of your file remains exactly the same) ...
@app.route('/add_song', methods=['POST'])
def add_song():
    """Endpoint to add a new song to the fingerprint database."""
    if redis_client is None:
        return jsonify({"error": "Database connection is not available."}), 503

    if 'file' not in request.files:
        return jsonify({"error": "No file part"}), 400
    file = request.files['file']
    if file.filename == '':
        return jsonify({"error": "No selected file"}), 400

    if file and allowed_file(file.filename):
        # We use the filename as the unique song identifier
        song_name = secure_filename(file.filename)
        filepath = os.path.join(app.config['UPLOAD_FOLDER'], song_name)
        file.save(filepath)

        # Generate and store fingerprints
        try:
            fingerprints = audio_fingerprinting.generate_fingerprints(filepath)
            if not fingerprints:
                 return jsonify({"error": f"Could not generate fingerprints for '{song_name}'."}), 500

            # Use a pipeline for efficient bulk insertion
            with redis_client.pipeline() as pipe:
                for f_hash, time_offset in fingerprints:
                    # Storing as: fingerprint_hash -> "song_name:time_offset"
                    pipe.hset("fingerprints", f_hash, f"{song_name}:{time_offset}")
                pipe.execute()

            # Add song metadata
            redis_client.hset("song_info", song_name, "Artist Name (Placeholder)")

        except Exception as e:
            return jsonify({"error": f"Could not process file: {e}"}), 500
        finally:
            if os.path.exists(filepath):
                os.remove(filepath) # Clean up the uploaded file

        return jsonify({"message": f"'{song_name}' was successfully added to the library."})

    return jsonify({"error": "File type not allowed"}), 400


@app.route('/identify_song', methods=['POST'])
def identify_song():
    """Endpoint to identify a song from a sample."""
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

        # This dictionary will store the count of matching fingerprints for each song
        matches = {}
        try:
            fingerprints = audio_fingerprinting.generate_fingerprints(filepath)

            # Find matches in Redis
            for f_hash, sample_time in fingerprints:
                result = redis_client.hget("fingerprints", f_hash)
                if result:
                    # result is in the format "song_name:db_time_offset"
                    song_name, db_time = result.split(":")
                    matches[song_name] = matches.get(song_name, 0) + 1

        except Exception as e:
            return jsonify({"error": f"Could not process file: {e}"}), 500
        finally:
            if os.path.exists(filepath):
                os.remove(filepath) # Clean up

        if not matches:
            return jsonify({"result": "No match found."})

        # Find the song with the highest score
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