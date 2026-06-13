import os
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///study_spots.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# --- Models ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    posts = db.relationship('Post', backref='author', lazy='dynamic')
    comments = db.relationship('Comment', backref='author', lazy='dynamic')
    reactions = db.relationship('Reaction', backref='user', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    content = db.Column(db.Text, nullable=False)
    location = db.Column(db.String(120), nullable=False)
    noise_level = db.Column(db.Integer, nullable=False)  # 1-5
    occupancy = db.Column(db.String(20), nullable=False)  # Empty, Quiet, Moderate, Busy, Packed
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    comments = db.relationship('Comment', backref='post', lazy='dynamic', cascade='all, delete-orphan')
    reactions = db.relationship('Reaction', backref='post', lazy='dynamic', cascade='all, delete-orphan')

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)

class Reaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    type = db.Column(db.String(20), default='like')  # only 'like' for now
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    post_id = db.Column(db.Integer, db.ForeignKey('post.id'), nullable=False)
    __table_args__ = (db.UniqueConstraint('user_id', 'post_id', name='unique_reaction'),)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# --- Moderation ---
BANNED_WORDS = ['slur1', 'slur2', 'bannedword']  # example, replace with actual list

def contains_banned(text):
    text_lower = text.lower()
    for word in BANNED_WORDS:
        if word in text_lower:
            return True
    return False

# --- Routes ---
@app.route('/')
def index():
    posts = Post.query.order_by(Post.timestamp.desc()).all()
    return render_template('index.html', posts=posts)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if not username or not password:
            flash('Username and password required.')
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash('Username already taken.')
            return render_template('register.html')
        user = User(username=username)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Registration successful. Please log in.')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        flash('Invalid username or password.')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@app.route('/post/new', methods=['POST'])
@login_required
def new_post():
    title = request.form['title'].strip()
    content = request.form['content'].strip()
    location = request.form['location'].strip()
    noise_level = request.form.get('noise_level', type=int)
    occupancy = request.form['occupancy']
    if not all([title, content, location, noise_level, occupancy]):
        flash('All fields required.')
        return redirect(url_for('index'))
    if noise_level < 1 or noise_level > 5:
        flash('Noise level must be 1-5.')
        return redirect(url_for('index'))
    if occupancy not in ['Empty', 'Quiet', 'Moderate', 'Busy', 'Packed']:
        flash('Invalid occupancy.')
        return redirect(url_for('index'))
    if contains_banned(title) or contains_banned(content):
        flash('Your post contains inappropriate language.')
        return redirect(url_for('index'))
    post = Post(title=title, content=content, location=location,
                noise_level=noise_level, occupancy=occupancy,
                author=current_user)
    db.session.add(post)
    db.session.commit()
    flash('Post created!')
    return redirect(url_for('index'))

@app.route('/post/<int:post_id>')
def post_detail(post_id):
    post = Post.query.get_or_404(post_id)
    comments = post.comments.order_by(Comment.timestamp.asc()).all()
    return render_template('post.html', post=post, comments=comments)

@app.route('/post/<int:post_id>/comment', methods=['POST'])
@login_required
def add_comment(post_id):
    post = Post.query.get_or_404(post_id)
    content = request.form['content'].strip()
    if not content:
        flash('Comment cannot be empty.')
        return redirect(url_for('post_detail', post_id=post_id))
    if contains_banned(content):
        flash('Comment contains inappropriate language.')
        return redirect(url_for('post_detail', post_id=post_id))
    comment = Comment(content=content, author=current_user, post=post)
    db.session.add(comment)
    db.session.commit()
    flash('Comment added.')
    return redirect(url_for('post_detail', post_id=post_id))

@app.route('/post/<int:post_id>/like', methods=['POST'])
@login_required
def like_post(post_id):
    post = Post.query.get_or_404(post_id)
    existing = Reaction.query.filter_by(user_id=current_user.id, post_id=post_id).first()
    if existing:
        db.session.delete(existing)
        db.session.commit()
        flash('Like removed.')
    else:
        reaction = Reaction(user_id=current_user.id, post_id=post_id)
        db.session.add(reaction)
        db.session.commit()
        flash('Liked!')
    return redirect(request.referrer or url_for('index'))

# --- Seed data ---
def seed_data():
    if User.query.first():
        return
    # Create a default user for seed posts
    demo = User(username='study_buddy')
    demo.set_password('password123')
    db.session.add(demo)
    db.session.commit()
    
    seed_posts = [
        {
            'title': 'Book Club Bar - quiet corner',
            'content': 'Great spot on E 3rd St. Plenty of outlets, good coffee. Noise level is moderate, but the back room is very quiet.',
            'location': 'Book Club Bar, 197 E 3rd St',
            'noise_level': 2,
            'occupancy': 'Moderate'
        },
        {
            'title': 'NYPL Schwarzman - iconic silence',
            'content': 'The Rose Main Reading Room is amazing for deep focus. Strict quiet rules enforced. Go early for a seat.',
            'location': 'NYPL Stephen A. Schwarzman Building',
            'noise_level': 1,
            'occupancy': 'Busy'
        },
        {
            'title': 'Hungry Ghost - cozy vibe',
            'content': 'Stumptown coffee and relaxed atmosphere. Gets crowded after 2pm. Good for group study.',
            'location': 'Hungry Ghost, Brooklyn',
            'noise_level': 3,
            'occupancy': 'Moderate'
        },
        {
            'title': 'Evergreen Library - hidden gem',
            'content': 'Almost always empty. Feels like you have a 3-story library to yourself. Very quiet.',
            'location': 'Evergreen Library, campus',
            'noise_level': 1,
            'occupancy': 'Empty'
        },
        {
            'title': 'Metropolitan Museum - inspiring',
            'content': 'Unique atmosphere among the art. Benches in galleries are great for reading. No wifi though.',
            'location': 'Metropolitan Museum of Art',
            'noise_level': 2,
            'occupancy': 'Quiet'
        },
    ]
    for p in seed_posts:
        post = Post(
            title=p['title'],
            content=p['content'],
            location=p['location'],
            noise_level=p['noise_level'],
            occupancy=p['occupancy'],
            author=demo
        )
        db.session.add(post)
    db.session.commit()

with app.app_context():
    db.create_all()
    seed_data()

if __name__ == '__main__':
    app.run(debug=True)
# adjust
