import { FormEvent, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { supabase } from '@/integrations/supabase/client';
import { ArrowRight, BookOpen } from 'lucide-react';

export default function ResetPassword() {
  const [ready, setReady] = useState(false);
  const [allowed, setAllowed] = useState(false);
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => { setAllowed(Boolean(data.session)); setReady(true); });
    const { data } = supabase.auth.onAuthStateChange((event, session) => {
      if (event === 'PASSWORD_RECOVERY') setAllowed(Boolean(session));
    });
    return () => data.subscription.unsubscribe();
  }, []);
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setMessage('');
    const { error } = await supabase.auth.updateUser({ password });
    setBusy(false);
    if (error) setMessage(error.message);
    else { setMessage('Your password has been updated. You can return to your learning space.'); setAllowed(false); await supabase.auth.signOut(); }
  }
  return <main className="auth-shell"><section className="auth-form-wrap"><div className="auth-form"><div className="brand"><span className="brand-icon"><BookOpen size={19}/></span> lumen<span>learn</span></div><div className="eyebrow">ACCOUNT RECOVERY</div><h2>Choose a new password.</h2>{!ready?<p className="auth-subtitle">Checking your secure reset link…</p>:allowed?<><p className="auth-subtitle">Use a password you haven't used for this account before.</p><form onSubmit={submit}><label>New password<input required minLength={8} type="password" autoComplete="new-password" value={password} onChange={e=>setPassword(e.target.value)} placeholder="At least 8 characters"/></label><button className="primary-btn auth-submit" disabled={busy}>{busy?'Updating…':'Update password'}<ArrowRight size={17}/></button></form></>:<p className="auth-subtitle">{message || 'This reset link is expired or already used. Request a new password reset email from sign in.'}</p>}{message && <p role="status" className="auth-subtitle">{message}</p>}<p className="auth-switch"><Link className="text-link" to="/">Return to sign in</Link></p></div></section></main>;
}
