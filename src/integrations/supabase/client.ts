import { createClient } from '@supabase/supabase-js';

const SUPABASE_URL = "https://xyoqhggpkkvdbwdphxwn.supabase.co";
const SUPABASE_PUBLISHABLE_KEY = "sb_publishable_wu-nVOH8xabJAGk6tuNYVw_X0NrEizN";

export const supabase = createClient(SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY);
