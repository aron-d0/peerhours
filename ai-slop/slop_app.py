# Peer Tutoring Matching System 🎓
# A simple Flask app to match students with tutors and track hours!

from flask import Flask, request, jsonify, render_template
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = 'supersecretkey123'

# Database (in memory)
tutors = [
    {"id": 1, "name": "John Smith", "subjects": ["Math", "Physics"], "available": "Mon-Fri 1PM-5PM", "hours": 0},
    {"id": 2, "name": "Jane Doe", "subjects": ["Programming", "Data Structures"], "available": "Tue-Thu 9AM-12PM", "hours": 0},
    {"id": 3, "name": "Mike Johnson", "subjects": ["English", "History"], "available": "Mon-Wed 2PM-4PM", "hours": 0},
]
sessions = []
session_id_counter = 1


@app.route('/')
def index():
    return render_template('index.html', tutors=tutors)


@app.route('/api/tutors', methods=['GET'])
def get_tutors():
    subject = request.args.get('subject')
    if subject:
        # Find tutors that teach this subject
        matched = [t for t in tutors if subject in t['subjects']]
        return jsonify(matched)
    return jsonify(tutors)


@app.route('/api/sessions', methods=['GET'])
def get_sessions():
    return jsonify(sessions)


@app.route('/api/sessions', methods=['POST'])
def create_session():
    global session_id_counter
    try:
        data = request.get_json()
        new_session = {
            "id": session_id_counter,
            "student_name": data.get('student_name'),
            "tutor_id": data.get('tutor_id'),
            "subject": data.get('subject'),
            "date": data.get('date'),
            "time": data.get('time'),
            "status": "booked",
            "hours": 0,
            "created_at": str(datetime.now())
        }
        sessions.append(new_session)
        session_id_counter += 1
        return jsonify({"success": True, "message": "Session booked successfully! 🎉", "session": new_session})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@app.route('/api/sessions/<int:id>/complete', methods=['POST'])
def complete_session(id):
    data = request.get_json()
    for s in sessions:
        if s['id'] == id:
            s['status'] = 'completed'
            s['hours'] = data.get('hours', 1)
            # Add hours to tutor
            for t in tutors:
                if t['id'] == s['tutor_id']:
                    t['hours'] += s['hours']
            return jsonify({"success": True, "message": "Session completed! Hours logged ✅"})
    return jsonify({"success": False, "message": "Session not found"})


@app.route('/api/sessions/<int:id>', methods=['DELETE'])
def delete_session(id):
    global sessions
    sessions = [s for s in sessions if s['id'] != id]
    return jsonify({"success": True, "message": "Session deleted"})


@app.route('/api/tutors/<int:id>/hours', methods=['GET'])
def tutor_hours(id):
    for t in tutors:
        if t['id'] == id:
            return jsonify({"tutor": t['name'], "hours": t['hours']})
    return jsonify({"success": False, "message": "Tutor not found"})


if __name__ == '__main__':
    app.run(debug=True)
